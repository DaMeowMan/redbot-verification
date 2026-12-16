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
