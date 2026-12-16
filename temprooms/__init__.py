from redbot.core.bot import Red

from .temprooms import TempRooms


async def setup(bot: Red) -> None:
    await bot.add_cog(TempRooms(bot))
