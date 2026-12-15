from redbot.core.bot import Red

from .gatekeeper import Gatekeeper


async def setup(bot: Red) -> None:
    await bot.add_cog(Gatekeeper(bot))
