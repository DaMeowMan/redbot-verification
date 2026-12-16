import asyncio
import logging
import re
import time
from typing import List, Optional

import discord
from redbot.core import Config, app_commands
from redbot.core.bot import Red
from redbot.core.commands import Cog

log = logging.getLogger("red.temprooms")

# Temporary rooms are created in this category
CATEGORY_ID = 1582899939330105547

DEFAULT_HOURS = 24  # used when no time is given
MAX_HOURS = 48  # nobody can ask for longer than this
MIN_MINUTES = 5  # shortest allowed room
MAX_ACTIVE_PER_USER = 3  # rooms one person can have open at once (admins are exempt)
MAX_WAIT = 900  # the waiter wakes at least this often (seconds) to re-check the real clock
RETRY_AFTER_FAILURE = 3600  # if a room can't be deleted, try again this much later (seconds)

UNITS = {"d": 86400, "h": 3600, "m": 60}


def parse_duration(text: str) -> Optional[int]:
    """'90m', '2h', '1d12h' or a plain number of hours -> seconds. None if it can't be read."""
    text = text.strip().lower().replace(" ", "")
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return int(float(text) * 3600)
    parts = re.findall(r"(\d+(?:\.\d+)?)([dhm])", text)
    if not parts or "".join(f"{number}{unit}" for number, unit in parts) != text:
        return None
    return int(sum(float(number) * UNITS[unit] for number, unit in parts))


class TempRooms(Cog):
    """Private temporary voice and text channels that delete themselves."""

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=630418275, force_registration=True)
        # Every room is stored with its real expiry time (a unix timestamp), so restarts don't matter
        self.config.register_guild(temp=[])
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None

    async def cog_load(self):
        # After a restart this deletes anything that expired while the bot was down,
        # then goes back to sleep until the next expiry (or doesn't run at all if there are no rooms).
        self._start_waiter()

    async def cog_unload(self):
        if self._task:
            self._task.cancel()

    async def red_delete_data_for_user(self, *, requester, user_id: int):
        for guild_id in await self.config.all_guilds():
            async with self.config.guild_from_id(guild_id).temp() as temp:
                for record in temp:
                    if record["owner"] == user_id:
                        record["owner"] = 0

    # ------------------------------------------------------------ the scheduler

    def _start_waiter(self):
        """(Re)start the waiter. It only lives while there is a room waiting to be deleted."""
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._waiter())

    async def _next_expiry(self) -> Optional[int]:
        times = [r["expires"] for data in (await self.config.all_guilds()).values() for r in data.get("temp", [])]
        return min(times) if times else None

    async def _waiter(self):
        try:
            await self.bot.wait_until_red_ready()
            while True:
                next_expiry = await self._next_expiry()
                if next_expiry is None:
                    return  # nothing left to delete, so nothing keeps running
                delay = next_expiry - time.time()
                if delay > 0:
                    # Sleep in short chunks and re-check the wall clock afterwards
                    await asyncio.sleep(min(delay, MAX_WAIT))
                    continue
                await self._reap()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("The temp room waiter crashed")

    async def _reap(self):
        """Delete every room whose time is up. Every expired record is either removed or pushed back."""
        now = time.time()
        async with self._lock:
            for guild_id, data in (await self.config.all_guilds()).items():
                records = data.get("temp", [])
                if not any(r["expires"] <= now for r in records):
                    continue
                guild = self.bot.get_guild(guild_id)
                remaining = []
                for record in records:
                    if record["expires"] > now:
                        remaining.append(record)
                        continue
                    if guild is None:
                        continue  # the bot isn't in that server any more, so there's nothing to delete
                    failed = False
                    for channel_id in (record["vc"], record["text"]):
                        channel = guild.get_channel(channel_id)
                        if channel is None:
                            continue  # already deleted by hand
                        try:
                            await channel.delete(reason="Temporary room expired")
                        except discord.NotFound:
                            pass
                        except discord.HTTPException:
                            log.warning("Could not delete temp channel %s in %s", channel_id, guild_id, exc_info=True)
                            failed = True
                    if failed:
                        record["expires"] = int(now) + RETRY_AFTER_FAILURE
                        remaining.append(record)
                await self.config.guild_from_id(guild_id).temp.set(remaining)

    # --------------------------------------------------------------- the command

    @app_commands.command(name="room")
    @app_commands.guild_only
    @app_commands.describe(
        name="Name for the voice and text channels",
        user1="Someone to invite",
        duration="How long it lasts, like 2h, 90m or 1d12h (max 48h). Default 24h.",
        user2="Another person to invite",
        user3="Another person to invite",
        user4="Another person to invite",
        user5="Another person to invite",
        user6="Another person to invite",
        user7="Another person to invite",
        user8="Another person to invite",
    )
    async def room(
        self,
        inter: discord.Interaction,
        name: app_commands.Range[str, 1, 90],
        user1: discord.Member,
        duration: Optional[str] = None,
        user2: Optional[discord.Member] = None,
        user3: Optional[discord.Member] = None,
        user4: Optional[discord.Member] = None,
        user5: Optional[discord.Member] = None,
        user6: Optional[discord.Member] = None,
        user7: Optional[discord.Member] = None,
        user8: Optional[discord.Member] = None,
    ):
        """Make a private temporary voice and text channel for the people you pick."""
        guild = inter.guild
        creator = inter.user
        assert guild and isinstance(creator, discord.Member)
        await inter.response.defer(ephemeral=True)

        # How long it lasts
        seconds = DEFAULT_HOURS * 3600
        if duration:
            parsed = parse_duration(duration)
            if parsed is None:
                return await inter.followup.send("I couldn't read that time. Try something like `2h`, `90m` or `1d12h`.")
            seconds = parsed
        if seconds < MIN_MINUTES * 60:
            return await inter.followup.send(f"A room has to last at least {MIN_MINUTES} minutes.")
        if seconds > MAX_HOURS * 3600:
            return await inter.followup.send(f"The longest a room can last is {MAX_HOURS} hours.")

        # Who gets in: the creator plus the people they picked (no bots, no duplicates)
        invited: List[discord.Member] = []
        for member in (creator, user1, user2, user3, user4, user5, user6, user7, user8):
            if member is not None and not member.bot and member not in invited:
                invited.append(member)

        category = guild.get_channel(CATEGORY_ID)
        if not isinstance(category, discord.CategoryChannel):
            return await inter.followup.send("I can't find the category for temporary rooms in this server.")
        my_perms = category.permissions_for(guild.me)
        if not (my_perms.view_channel and my_perms.manage_channels):
            return await inter.followup.send("I need **View Channel** and **Manage Channels** in that category.")

        if not creator.guild_permissions.administrator:
            records = await self.config.guild(guild).temp()
            if sum(1 for r in records if r["owner"] == creator.id) >= MAX_ACTIVE_PER_USER:
                return await inter.followup.send(f"You already have {MAX_ACTIVE_PER_USER} rooms open. Wait for one to close first.")

        # Only the invited people (and the bot) can see these channels
        text_allow = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True,
            embed_links=True, add_reactions=True,
        )
        voice_allow = discord.PermissionOverwrite(
            view_channel=True, connect=True, speak=True, stream=True, use_voice_activation=True,
        )

        def overwrites(allow: discord.PermissionOverwrite, bot_allow: discord.PermissionOverwrite):
            result = {guild.default_role: discord.PermissionOverwrite(view_channel=False), guild.me: bot_allow}
            for member in invited:
                result[member] = allow
            return result

        voice = None
        text = None
        expires = int(time.time()) + seconds
        try:
            voice = await guild.create_voice_channel(
                name,
                category=category,
                overwrites=overwrites(voice_allow, discord.PermissionOverwrite(view_channel=True, manage_channels=True, connect=True)),
                reason=f"Temporary room for {creator}",
            )
            text = await guild.create_text_channel(
                re.sub(r"\s+", "-", name.strip().lower()),
                category=category,
                overwrites=overwrites(text_allow, discord.PermissionOverwrite(view_channel=True, manage_channels=True, send_messages=True)),
                reason=f"Temporary room for {creator}",
            )
        except discord.HTTPException:
            log.warning("Could not create a temp room", exc_info=True)
            if voice is not None:
                try:
                    await voice.delete(reason="Temporary room could not be finished")
                except discord.HTTPException:
                    pass
            return await inter.followup.send("I couldn't create the channels. The category might be full (50 channels max).")

        async with self._lock:
            async with self.config.guild(guild).temp() as temp:
                temp.append({"vc": voice.id, "text": text.id, "expires": expires, "owner": creator.id})
        self._start_waiter()  # makes sure the new expiry is being waited for

        mentions = " ".join(member.mention for member in invited)
        embed = discord.Embed(
            title=f"🔒 {name}",
            description=f"Private room for {mentions}\n\nThis room is deleted <t:{expires}:R> (<t:{expires}:f>).",
            color=discord.Color.blurple(),
        )
        try:
            await text.send(embed=embed, allowed_mentions=discord.AllowedMentions(users=invited))
        except discord.HTTPException:
            pass
        await inter.followup.send(f"✅ Created {text.mention} and {voice.mention}. They're deleted <t:{expires}:R>.")
