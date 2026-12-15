import logging
import random
import re
import time
from typing import List, Optional, Tuple

import discord
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.commands import Cog

log = logging.getLogger("red.gatekeeper")

# Lesbian flag colours, picked at random for each embed
PALETTE = [0xD52D00, 0xEF7627, 0xFF9A56, 0xD162A4, 0xB55690, 0xA30262]
SPARKLES = ["🐾", "🌸", "🎀", "💖", "🧡", "🤍", "💗", "✨"]

WAITING_TITLES = ["🐾 Hold up, cutie!", "🎀 One sec, sweetheart!", "🌸 Almost in!", "✨ Paws right there!"]
WELCOME_TITLES = ["💖 You're in!", "🐾 Welcome to the den!", "🌸 Come on in, cutie!", "🎀 Approved!"]
WELCOME_LINES = [
    "{member} just padded into the den! Say hi and be soft with them 🐾",
    "Everybody wave at {member}, they made it in! 💖",
    "{member} is officially one of us now. Gay rights, soft paws, and comfy vibes await 🌸",
    "A new cutie has arrived: {member}! Make some room on the couch 🎀",
]

# --------------------------------------------------------------- yes / no reading

POS_RE = re.compile(
    r"^(y+e+s+|y+e+a+h*|y+e+p+|y+u+p+|y+a+s+|y+e+|y+a+|y|ok+a*y*|sure|fine|allow(ed)?|accept(ed)?|approv(e|ed)|"
    r"definitely|absolutely|ofc)$"
)
NEG_RE = re.compile(
    r"^(n+o+|n+o+p+e+|n+a+h+|n+a+w+|nuh+|n|den(y|ied)|reject(ed)?|decline(d)?|kick(ed)?|d(o)?n'?t|never|nay|"
    r"refuse(d)?|not)$"
)
POS_PHRASES = [
    "let them in", "let her in", "let him in", "let em in", "let 'em in", "go ahead", "of course", "why not",
    "sounds good", "hell yes", "hell yeah", "for sure", "do it", "all good", "they're good", "theyre good",
]
POS_EMOJI = ("✅", "👍", "☑️", "✔️")
NEG_EMOJI = ("❌", "👎", "🚫", "✖️", "💔")


def classify(text: str) -> Optional[str]:
    """Read a reply as "yes", "no", "both" (mixed signals) or None (not an answer)."""
    lowered = text.lower()
    phrase_hit = False
    for phrase in POS_PHRASES:
        if phrase in lowered:
            phrase_hit = True
            lowered = lowered.replace(phrase, " ")
    tokens = re.findall(r"[a-z']+", lowered)
    word_pos = any(POS_RE.match(t) for t in tokens) or any(e in text for e in POS_EMOJI)
    neg = any(NEG_RE.match(t) for t in tokens) or any(e in text for e in NEG_EMOJI)
    if neg and word_pos:
        return "both"
    if neg:
        return "no"  # a negative wins over phrases like "let them in" ("don't let them in")
    if word_pos or phrase_hit:
        return "yes"
    return None


# ------------------------------------------------------------------ the buttons


class DecisionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"gate:(?P<action>allow|deny):(?P<guild>[0-9]+):(?P<user>[0-9]+)",
):
    """Allow / deny buttons on the DM. They keep working after the bot restarts."""

    def __init__(self, action: str, guild_id: int, user_id: int):
        allow = action == "allow"
        super().__init__(
            discord.ui.Button(
                label="Let them in" if allow else "Not today",
                emoji="💖" if allow else "💔",
                style=discord.ButtonStyle.success if allow else discord.ButtonStyle.danger,
                custom_id=f"gate:{action}:{guild_id}:{user_id}",
            )
        )
        self.action = action
        self.guild_id = guild_id
        self.user_id = user_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match, /):
        return cls(match["action"], int(match["guild"]), int(match["user"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Gatekeeper")
        if cog is None:
            return await interaction.response.send_message("The gatekeeper isn't loaded right now.", ephemeral=True)
        await cog.handle_button(interaction, self.action == "allow", self.guild_id, self.user_id)


def decision_view(guild_id: int, user_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(DecisionButton("allow", guild_id, user_id))
    view.add_item(DecisionButton("deny", guild_id, user_id))
    return view


# --------------------------------------------------------------------- the cog


class Gatekeeper(Cog):
    """New members have to be approved first. The approver gets a DM and answers yes or no."""

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=772190345, force_registration=True)
        self.config.register_guild(
            enabled=False,
            member_role=None,  # given when someone is approved
            pending_role=None,  # given while someone waits (optional, e.g. to see a waiting-room channel)
            channel=None,  # welcome messages and fallback notices
            approvers=[],  # empty means the server owner
            strict=False,  # True: only accept answers that are replies to the request message
            pending={},  # user id -> {"joined": timestamp, "msgs": [[approver id, message id, channel id]]}
        )

    async def cog_load(self):
        try:
            self.bot.add_dynamic_items(DecisionButton)
        except Exception:
            log.warning("Could not register the persistent buttons; text replies still work", exc_info=True)

    async def cog_unload(self):
        try:
            self.bot.remove_dynamic_items(DecisionButton)
        except Exception:  # noqa
            pass

    async def red_delete_data_for_user(self, *, requester, user_id: int):
        for guild_id in await self.config.all_guilds():
            async with self.config.guild_from_id(guild_id).pending() as pending:
                pending.pop(str(user_id), None)

    # ---------------------------------------------------------------- embeds

    @staticmethod
    def _embed(title: str, description: str, guild: Optional[discord.Guild] = None) -> discord.Embed:
        embed = discord.Embed(title=title, description=description, color=discord.Color(random.choice(PALETTE)))
        if guild:
            embed.set_footer(text=f"{random.choice(SPARKLES)} {guild.name}")
        return embed

    def _waiting_embed(self, guild: discord.Guild) -> discord.Embed:
        return self._embed(
            random.choice(WAITING_TITLES),
            f"Welcome to **{guild.name}**! ✨\n\n"
            "Your request needs to be **approved first** before you can come in. "
            "A mod has been pinged, so sit tight, get comfy, and you'll get a DM when it's sorted 💖",
            guild,
        )

    def _request_embed(self, member: discord.Member) -> discord.Embed:
        embed = self._embed(
            f"{random.choice(SPARKLES)} New join request",
            f"{member.mention} (**{member}**) wants to join **{member.guild.name}**.\n\n"
            "**Allow?**\nReply **yes** or **no** to this message, or tap a button below 💖",
            member.guild,
        )
        embed.add_field(name="Account created", value=f"<t:{int(member.created_at.timestamp())}:R>")
        embed.add_field(name="User ID", value=f"`{member.id}`")
        embed.set_thumbnail(url=member.display_avatar.url)
        return embed

    def _approved_embed(self, guild: discord.Guild) -> discord.Embed:
        return self._embed(
            random.choice(WELCOME_TITLES),
            f"Your request was **approved**! Welcome to **{guild.name}** 🐾\n"
            "Come say hi, be kind, and make yourself at home 💖",
            guild,
        )

    def _denied_embed(self, guild: discord.Guild) -> discord.Embed:
        return self._embed(
            "💔 Your request was denied",
            f"Sorry, your request to join **{guild.name}** was denied, so you've been removed from the server. "
            "Take care of yourself 🌸",
            guild,
        )

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _approvers(guild: discord.Guild, data: dict) -> List[int]:
        return list(data["approvers"]) or ([guild.owner_id] if guild.owner_id else [])

    async def _dm(self, user: discord.abc.User, embed: discord.Embed, view: Optional[discord.ui.View] = None):
        try:
            return await user.send(embed=embed, view=view) if view else await user.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            return None

    async def _send_request(self, guild: discord.Guild, member: discord.Member, approver_id: int):
        try:
            approver = self.bot.get_user(approver_id) or await self.bot.fetch_user(approver_id)
        except discord.HTTPException:
            return None
        message = await self._dm(approver, self._request_embed(member), decision_view(guild.id, member.id))
        if message is None:
            log.warning("Could not DM approver %s about %s", approver_id, member.id)
            return None
        return [approver_id, message.id, message.channel.id]

    async def _close_requests(self, info: dict, embed: discord.Embed):
        """Replace every request DM with the final result and remove its buttons."""
        for approver_id, message_id, _channel_id in info.get("msgs", []):
            try:
                approver = self.bot.get_user(approver_id) or await self.bot.fetch_user(approver_id)
                dm = await approver.create_dm()
                await dm.get_partial_message(message_id).edit(embed=embed, view=None)
            except discord.HTTPException:
                pass

    async def _channel(self, guild: discord.Guild, data: dict) -> Optional[discord.TextChannel]:
        channel = guild.get_channel(data["channel"]) if data["channel"] else None
        if channel and channel.permissions_for(guild.me).send_messages:
            return channel  # type: ignore
        return None

    # --------------------------------------------------------------- the flow

    @Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        guild = member.guild
        if await self.bot.cog_disabled_in_guild(self, guild):
            return
        data = await self.config.guild(guild).all()
        if not data["enabled"]:
            return

        pending_role = guild.get_role(data["pending_role"]) if data["pending_role"] else None
        if pending_role:
            try:
                await member.add_roles(pending_role, reason="Waiting for join approval")
            except discord.HTTPException:
                log.warning("Could not give the pending role to %s", member.id, exc_info=True)

        async with self.config.guild(guild).pending() as pending:
            pending[str(member.id)] = {"joined": int(time.time()), "msgs": []}

        channel = await self._channel(guild, data)
        if await self._dm(member, self._waiting_embed(guild)) is None and channel:
            await channel.send(
                content=member.mention,
                embed=self._waiting_embed(guild),
                allowed_mentions=discord.AllowedMentions(users=[member]),
            )

        messages = []
        for approver_id in self._approvers(guild, data):
            sent = await self._send_request(guild, member, approver_id)
            if sent:
                messages.append(sent)
        if not messages:
            log.warning("Nobody could be DMed about %s joining %s", member.id, guild.id)
            if channel:
                await channel.send(
                    f"⚠️ {member.mention} is waiting for approval but I couldn't DM the approvers. "
                    "A mod can use `gate approve` or `gate deny`.",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        async with self.config.guild(guild).pending() as pending:
            if str(member.id) in pending:
                pending[str(member.id)]["msgs"] = messages

    @Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        async with self.config.guild(member.guild).pending() as pending:
            info = pending.pop(str(member.id), None)
        if info:
            await self._close_requests(
                info, self._embed("💨 They left", f"**{member}** left before a decision was made.", member.guild)
            )

    async def _decide(self, guild: discord.Guild, user_id: int, allow: bool, by: str) -> Tuple[bool, discord.Embed]:
        """Carry out a decision. Returns (done, embed describing what happened)."""
        async with self.config.guild(guild).pending() as pending:
            info = pending.pop(str(user_id), None)
        if info is None:
            return False, self._embed(
                "🌸 Nothing to do",
                "That person isn't waiting for approval (or was already dealt with), so I left them alone 🐾",
                guild,
            )

        data = await self.config.guild(guild).all()
        member = guild.get_member(user_id)
        if member is None:
            embed = self._embed("💨 They left", "They left the server before a decision could be applied.", guild)
            await self._close_requests(info, embed)
            return True, embed

        problems = []
        if allow:
            member_role = guild.get_role(data["member_role"]) if data["member_role"] else None
            pending_role = guild.get_role(data["pending_role"]) if data["pending_role"] else None
            try:
                if member_role:
                    await member.add_roles(member_role, reason=f"Join approved by {by}")
                if pending_role and pending_role in member.roles:
                    await member.remove_roles(pending_role, reason=f"Join approved by {by}")
            except discord.HTTPException:
                problems.append("I couldn't change their roles. Check that my role is above theirs and that I can manage roles.")
            await self._dm(member, self._approved_embed(guild))
            channel = await self._channel(guild, data)
            if channel:
                await channel.send(
                    embed=self._embed(
                        random.choice(WELCOME_TITLES), random.choice(WELCOME_LINES).format(member=member.mention), guild
                    ),
                    allowed_mentions=discord.AllowedMentions(users=[member]),
                )
            description = f"💖 **{member}** is in! Approved by {by}."
            title = "✅ Approved"
        else:
            member_role = guild.get_role(data["member_role"]) if data["member_role"] else None
            if member_role and member_role in member.roles:
                embed = self._embed(
                    "🌸 Left alone",
                    f"**{member}** already has the {member_role.name} role, so someone already let them in. I didn't kick them.",
                    guild,
                )
                await self._close_requests(info, embed)
                return True, embed
            await self._dm(member, self._denied_embed(guild))
            try:
                await member.kick(reason=f"Join request denied by {by}")
            except discord.HTTPException:
                problems.append("I couldn't kick them. Check that I have the Kick Members permission and that my role is above theirs.")
            description = f"💔 **{member}** was denied and kicked by {by}."
            title = "🚫 Denied"

        if problems:
            description += "\n\n⚠️ " + "\n⚠️ ".join(problems)
        embed = self._embed(title, description, guild)
        await self._close_requests(info, embed)
        return True, embed

    async def handle_button(self, interaction: discord.Interaction, allow: bool, guild_id: int, user_id: int):
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return await interaction.response.send_message("I'm not in that server anymore.", ephemeral=True)
        data = await self.config.guild(guild).all()
        if interaction.user.id not in self._approvers(guild, data):
            return await interaction.response.send_message("That's not yours to decide, cutie 🐾", ephemeral=True)
        await interaction.response.defer()
        _done, embed = await self._decide(guild, user_id, allow, str(interaction.user))
        try:
            await interaction.edit_original_response(embed=embed, view=None)
        except discord.HTTPException:
            pass

    @Cog.listener()
    async def on_message(self, message: discord.Message):
        """Approvers can answer in the DM with a plain yes or no, or by replying to the request."""
        if message.guild is not None or message.author.bot or not message.content:
            return

        entries = []  # (guild, user id, info, strict)
        for guild_id, data in (await self.config.all_guilds()).items():
            guild = self.bot.get_guild(guild_id)
            if guild is None or not data.get("pending"):
                continue
            if message.author.id not in self._approvers(guild, data):
                continue
            for user_id, info in data["pending"].items():
                entries.append((guild, int(user_id), info, data["strict"]))
        if not entries:
            return

        ref_id = message.reference.message_id if message.reference else None
        target = None
        if ref_id is not None:
            for entry in entries:
                if any(m[0] == message.author.id and m[1] == ref_id for m in entry[2].get("msgs", [])):
                    target = entry
            if target is None:
                return  # a reply to something else
        else:
            # Plain messages only count when they are short and unambiguous, so normal chats are left alone
            if len(message.content.split()) > 6 or classify(message.content) is None:
                return
            plain = [e for e in entries if not e[3]]
            if not plain:
                return
            if len(plain) > 1:
                return await message.reply(
                    embed=self._embed(
                        "🐾 Which one?",
                        f"You have **{len(plain)}** requests waiting. Reply directly to the request you mean, "
                        "or tap its buttons 💖",
                    ),
                    mention_author=False,
                )
            target = plain[0]

        verdict = classify(message.content)
        if verdict is None:
            return await message.reply("Just say **yes** or **no** 💖", mention_author=False)
        if verdict == "both":
            return await message.reply("I got mixed signals there 🌸 Is it a **yes** or a **no**?", mention_author=False)

        guild, user_id, _info, _strict = target
        _done, embed = await self._decide(guild, user_id, verdict == "yes", str(message.author))
        await message.reply(embed=embed, mention_author=False)

    # ----------------------------------------------------------------- setup

    @commands.group()
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def gate(self, ctx: commands.Context):
        """Join approval settings."""

    @gate.command(name="enable")
    async def gate_enable(self, ctx: commands.Context):
        """Start asking for approval when people join."""
        await self.config.guild(ctx.guild).enabled.set(True)
        await ctx.send("🐾 The gate is **on**. New members now need approval.")

    @gate.command(name="disable")
    async def gate_disable(self, ctx: commands.Context):
        """Stop asking for approval."""
        await self.config.guild(ctx.guild).enabled.set(False)
        await ctx.send("🌸 The gate is **off**. Anyone already waiting can still be approved or denied.")

    @gate.command(name="memberrole")
    async def gate_memberrole(self, ctx: commands.Context, role: Optional[discord.Role] = None):
        """Set the role given when someone is approved. Leave empty to clear it."""
        await self.config.guild(ctx.guild).member_role.set(role.id if role else None)
        await ctx.send(f"💖 Approved members will get {role.mention}." if role else "Cleared the member role.",
                       allowed_mentions=discord.AllowedMentions.none())

    @gate.command(name="pendingrole")
    async def gate_pendingrole(self, ctx: commands.Context, role: Optional[discord.Role] = None):
        """Set an optional role given while someone waits (handy for a waiting-room channel). Leave empty to clear."""
        await self.config.guild(ctx.guild).pending_role.set(role.id if role else None)
        await ctx.send(f"🌸 Waiting members will get {role.mention}." if role else "Cleared the pending role.",
                       allowed_mentions=discord.AllowedMentions.none())

    @gate.command(name="channel")
    async def gate_channel(self, ctx: commands.Context, channel: Optional[discord.TextChannel] = None):
        """Set the channel for welcome messages. Leave empty to clear it."""
        await self.config.guild(ctx.guild).channel.set(channel.id if channel else None)
        await ctx.send(f"🎀 Welcome messages will go to {channel.mention}." if channel else "Cleared the welcome channel.")

    @gate.command(name="addapprover")
    async def gate_addapprover(self, ctx: commands.Context, user: discord.User):
        """Let someone else get the DMs and decide. Until you add anyone, the server owner is the approver."""
        async with self.config.guild(ctx.guild).approvers() as approvers:
            if user.id not in approvers:
                approvers.append(user.id)
        await ctx.send(f"✨ **{user}** can now approve or deny join requests.")

    @gate.command(name="removeapprover")
    async def gate_removeapprover(self, ctx: commands.Context, user: discord.User):
        """Remove an approver."""
        async with self.config.guild(ctx.guild).approvers() as approvers:
            if user.id in approvers:
                approvers.remove(user.id)
        await ctx.send(f"Removed **{user}** from the approvers.")

    @gate.command(name="strict")
    async def gate_strict(self, ctx: commands.Context, on_or_off: bool):
        """When on, only answers that are Discord replies to the request message count (safer if you chat with the bot in DMs)."""
        await self.config.guild(ctx.guild).strict.set(on_or_off)
        await ctx.send(f"Strict replies are **{'on' if on_or_off else 'off'}**.")

    @gate.command(name="settings")
    async def gate_settings(self, ctx: commands.Context):
        """Show the current settings."""
        data = await self.config.guild(ctx.guild).all()
        guild = ctx.guild

        def role(role_id):
            found = guild.get_role(role_id) if role_id else None
            return found.mention if found else "not set"

        approvers = ", ".join(f"<@{i}>" for i in self._approvers(guild, data)) or "nobody"
        channel = f"<#{data['channel']}>" if data["channel"] else "not set"
        embed = self._embed(
            "🐾 Gatekeeper settings",
            f"The gate is **{'on' if data['enabled'] else 'off'}**.",
            guild,
        )
        embed.add_field(name="Member role", value=role(data["member_role"]))
        embed.add_field(name="Pending role", value=role(data["pending_role"]))
        embed.add_field(name="Welcome channel", value=channel)
        embed.add_field(name="Approvers", value=approvers, inline=False)
        embed.add_field(name="Strict replies", value="on" if data["strict"] else "off")
        embed.add_field(name="Waiting now", value=str(len(data["pending"])))
        warnings = []
        perms = guild.me.guild_permissions
        if not perms.manage_roles:
            warnings.append("I need **Manage Roles** to hand out roles.")
        if not perms.kick_members:
            warnings.append("I need **Kick Members** to remove denied people.")
        if not data["member_role"]:
            warnings.append("No member role is set, so approving someone won't give them access to anything.")
        if warnings:
            embed.add_field(name="⚠️ Heads up", value="\n".join(warnings), inline=False)
        await ctx.send(embed=embed)

    @gate.command(name="pending")
    async def gate_pending(self, ctx: commands.Context):
        """List who is waiting for a decision."""
        pending = await self.config.guild(ctx.guild).pending()
        if not pending:
            return await ctx.send("🌸 Nobody is waiting right now.")
        lines = [f"<@{user_id}>, joined <t:{info['joined']}:R>" for user_id, info in pending.items()]
        await ctx.send(
            embed=self._embed("🐾 Waiting for a decision", "\n".join(lines), ctx.guild),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @gate.command(name="approve")
    async def gate_approve(self, ctx: commands.Context, member: discord.Member):
        """Approve someone who is waiting, without using the DM."""
        _done, embed = await self._decide(ctx.guild, member.id, True, str(ctx.author))
        await ctx.send(embed=embed)

    @gate.command(name="deny")
    async def gate_deny(self, ctx: commands.Context, member: discord.Member):
        """Deny someone who is waiting. They are kicked, not banned."""
        _done, embed = await self._decide(ctx.guild, member.id, False, str(ctx.author))
        await ctx.send(embed=embed)

    @gate.command(name="preview")
    async def gate_preview(self, ctx: commands.Context):
        """Show every message the gate sends, using you as the example, without changing anything."""
        guild = ctx.guild
        await ctx.send(content="**What a new member sees:**", embed=self._waiting_embed(guild))
        await ctx.send(content="**What the approver gets** (the buttons do nothing here):", embed=self._request_embed(ctx.author))
        await ctx.send(content="**If they're approved:**", embed=self._approved_embed(guild))
        await ctx.send(content="**If they're denied:**", embed=self._denied_embed(guild))
