from redbot.core import commands, Config
from redbot.core.bot import Red
import discord


class Verification(commands.Cog):
    """Simple verification system.

    On join the bot gives the unverified role and DMs the user to contact @catman365.
    Admins can then run [p]verify @user to promote them to the Member role.
    """

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=9876543210, force_registration=True)
        default_guild = {
            "unverified_role": None,
            "member_role": None,
        }
        self.config.register_guild(**default_guild)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return

        unverified_id = await self.config.guild(member.guild).unverified_role()
        if not unverified_id:
            return

        role = member.guild.get_role(unverified_id)
        if role:
            try:
                await member.add_roles(role, reason="Auto-assigned on join")
            except discord.Forbidden:
                pass

        try:
            await member.send(
                "Hey! To get verified in the server, please DM **@catman365**."
            )
        except discord.Forbidden:
            # User has DMs closed
            pass

    @commands.command()
    @commands.guild_only()
    @commands.admin_or_permissions(manage_roles=True)
    async def verify(self, ctx: commands.Context, member: discord.Member):
        """Verify a member (admin only).

        Removes the Unverified role and gives the Member role.
        """
        unverified_id = await self.config.guild(ctx.guild).unverified_role()
        member_id = await self.config.guild(ctx.guild).member_role()

        if not unverified_id or not member_id:
            return await ctx.send("Roles not set up yet. Use `[p]verisetup` first.")

        unverified = ctx.guild.get_role(unverified_id)
        member_role = ctx.guild.get_role(member_id)

        if not unverified or not member_role:
            return await ctx.send("One of the roles no longer exists. Please re-run setup.")

        try:
            if unverified in member.roles:
                await member.remove_roles(unverified, reason=f"Verified by {ctx.author}")
            if member_role not in member.roles:
                await member.add_roles(member_role, reason=f"Verified by {ctx.author}")
        except discord.Forbidden:
            return await ctx.send("I don't have permission to manage those roles.")

        try:
            await member.send("You have been verified. Welcome!")
        except discord.Forbidden:
            pass

        await ctx.send(f"{member.mention} has been verified.")

    @commands.group()
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def verisetup(self, ctx: commands.Context):
        """Setup commands for the verification system."""
        if ctx.invoked_subcommand is None:
            await ctx.send_help()

    @verisetup.command(name="unverified")
    async def set_unverified(self, ctx: commands.Context, role: discord.Role):
        """Set the Unverified role."""
        await self.config.guild(ctx.guild).unverified_role.set(role.id)
        await ctx.send(f"Unverified role set to **{role.name}**.")

    @verisetup.command(name="member")
    async def set_member(self, ctx: commands.Context, role: discord.Role):
        """Set the Member role."""
        await self.config.guild(ctx.guild).member_role.set(role.id)
        await ctx.send(f"Member role set to **{role.name}**.")

    @verisetup.command(name="show")
    async def show_settings(self, ctx: commands.Context):
        """Show current verification settings."""
        unverified_id = await self.config.guild(ctx.guild).unverified_role()
        member_id = await self.config.guild(ctx.guild).member_role()

        unverified = ctx.guild.get_role(unverified_id) if unverified_id else None
        member = ctx.guild.get_role(member_id) if member_id else None

        await ctx.send(
            f"**Current settings:**\n"
            f"Unverified role: {unverified.mention if unverified else 'Not set'}\n"
            f"Member role: {member.mention if member else 'Not set'}"
        )
