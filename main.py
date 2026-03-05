import os
import discord
from discord.ext import commands
from discord import ui
import asyncio
from datetime import datetime

# Hardcoded IDs
GUILD_ID = 1407568064987533473
PANEL_CHANNEL_ID = 1468769718029779146
TICKET_CATEGORY_ID = 1468769662841126955
SUPPORT_ROLE_ID = 1471958610526343188
ADMIN_ROLE_ID = 1466102368356798801
LOG_CHANNEL_ID = 1479217321074753606
RATING_CHANNEL_ID = 1477410714158371050

EMBED_COLOR = 0x7208f5
SUCCESS_ICON = "https://media.discordapp.net/attachments/1395389318628905063/1479219099161727037/copyright-success.png"
WAIT_ICON = "https://media.discordapp.net/attachments/1395389318628905063/1479219099572633631/copyright-wait.png"

intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

tickets = {}  # user_id -> ticket info
ticket_counter = 0
cooldowns = {}

# ---------------- Ticket Panel ----------------
class TicketSelect(ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Support Ticket", description="Open a ticket for support."),
            discord.SelectOption(label="Administrator Ticket", description="Open a ticket to speak to an administrator.")
        ]
        super().__init__(placeholder="Please select a type to open a ticket.", options=options)

    async def callback(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        now = datetime.utcnow()

        # Cooldown check
        if user_id in cooldowns and (now - cooldowns[user_id]).total_seconds() < 30:
            return await interaction.response.send_message("You must wait 30 seconds before creating another ticket.", ephemeral=True)

        # Already open ticket check
        if user_id in tickets:
            return await interaction.response.send_message("You already have an open ticket.", ephemeral=True)

        cooldowns[user_id] = now

        ticket_type = self.values[0]
        modal = TicketModal(ticket_type)
        await interaction.response.send_modal(modal)


class TicketModal(ui.Modal, title="Ticket System"):
    def __init__(self, ticket_type):
        super().__init__()
        self.ticket_type = ticket_type
        self.reason = ui.TextInput(
            label="Reason",
            placeholder="Please provide all the details of the reason for opening the ticket.",
            required=True
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction):
        global ticket_counter
        ticket_counter += 1
        ticket_id = f"ticket-{ticket_counter:03d}"

        guild = bot.get_guild(GUILD_ID)
        category = guild.get_channel(TICKET_CATEGORY_ID)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True)
        }

        if self.ticket_type == "Support Ticket":
            overwrites[guild.get_role(SUPPORT_ROLE_ID)] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
            overwrites[guild.get_role(ADMIN_ROLE_ID)] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        else:
            overwrites[guild.get_role(ADMIN_ROLE_ID)] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        channel = await guild.create_text_channel(ticket_id, category=category, overwrites=overwrites)

        tickets[interaction.user.id] = {
            "id": ticket_id,
            "channel": channel.id,
            "opened_by": interaction.user,
            "reason": str(self.reason),
            "claimed_by": None,
            "opened_at": datetime.utcnow()
        }

        embed = discord.Embed(title="Ticket Created", description=f"Your ticket has been created successfully. Please head over to {channel.mention}", color=EMBED_COLOR)
        embed.set_thumbnail(url=SUCCESS_ICON)
        await interaction.response.send_message(embed=embed, ephemeral=True)

        # Ticket channel embeds
        main_embed = discord.Embed(title=f"Ticket Created – {self.ticket_type}", description="Please wait for the staff to assist you.\nTo save time, please write the full reason for opening the ticket.", color=EMBED_COLOR)
        main_embed.set_thumbnail(url=WAIT_ICON)

        reason_embed = discord.Embed(title="Ticket System - Reason", description=str(self.reason), color=EMBED_COLOR)

        view = TicketView(interaction.user.id)
        await channel.send(embeds=[main_embed, reason_embed], view=view)


class TicketView(ui.View):
    def __init__(self, opener_id):
        super().__init__(timeout=None)
        self.opener_id = opener_id
        self.claimed_by = None

    @ui.button(label="Claim", style=discord.ButtonStyle.success)
    async def claim(self, interaction: discord.Interaction, button: ui.Button):
        if self.claimed_by:
            return await interaction.response.send_message("This ticket is already claimed.", ephemeral=True)
        self.claimed_by = interaction.user
        embed = discord.Embed(title="Ticket Claimed", description=f"The ticket has been claimed by {interaction.user.mention}.", color=EMBED_COLOR)
        embed.set_thumbnail(url=SUCCESS_ICON)
        await interaction.response.send_message(embed=embed)

    @ui.button(label="Unclaim", style=discord.ButtonStyle.secondary)
    async def unclaim(self, interaction: discord.Interaction, button: ui.Button):
        if self.claimed_by != interaction.user:
            return await interaction.response.send_message("You cannot unclaim this ticket.", ephemeral=True)
        self.claimed_by = None
        await interaction.response.send_message("Ticket has been unclaimed.", ephemeral=True)

    @ui.button(label="Close", style=discord.ButtonStyle.danger)
    async def close(self, interaction: discord.Interaction, button: ui.Button):
        ticket = tickets.get(self.opener_id)
        if not ticket:
            return await interaction.response.send_message("Ticket not found.", ephemeral=True)

        channel = interaction.guild.get_channel(ticket["channel"])
        await channel.set_permissions(ticket["opened_by"], send_messages=False, view_channel=True)

        log_channel = interaction.guild.get_channel(LOG_CHANNEL_ID)
        await log_channel.send(f"Ticket {ticket['id']} closed by {interaction.user.mention}")

        # DM user
        dm_text = (
            f"Your ticket has been closed.\n\n"
            f"Opened By: {ticket['opened_by']}\n"
            f"Claimed By: {ticket['claimed_by']}\n"
            f"Reason: {ticket['reason']}\n"
            f"Closed By: {interaction.user}\n\n"
            f"Opened At: {ticket['opened_at']}\n"
            f"Closed At: {datetime.utcnow()}\n\n"
            f"Ticket ID: {ticket['id']}"
        )
        try:
            await ticket["opened_by"].send(dm_text)
            await ticket["opened_by"].send(view=RatingView(ticket["opened_by"], self.claimed_by))
        except:
            pass

        del tickets[self.opener_id]
        await interaction.response.send_message("Ticket closed.", ephemeral=True)


class RatingView(ui.View):
    def __init__(self, user, staff):
        super().__init__(timeout=None)
        self.user = user
        self.staff = staff
        self.rated = False

    @ui.button(label="⭐", style=discord.ButtonStyle.primary)
    async def rate1(self, interaction: discord.Interaction, button: ui.Button):
        await self._rate(interaction, 1)

    @ui.button(label="⭐⭐", style=discord.ButtonStyle.primary)
    async def rate2(self, interaction: discord.Interaction, button: ui.Button):
        await self._rate(interaction, 2)

    @ui.button(label="⭐⭐⭐", style=discord.ButtonStyle.primary)
    async def rate3(self, interaction: discord.Interaction, button: ui.Button):
        await self._rate(interaction, 3)

    @ui.button(label="⭐⭐⭐⭐", style=discord.ButtonStyle.primary)
    async def rate4(self, interaction: discord.Interaction, button: ui.Button):
        await self._rate(interaction, 4)

    @ui.button(label="⭐⭐⭐⭐⭐", style=discord.ButtonStyle.primary)
    async def rate5(self, interaction: discord.Interaction, button: ui.Button):
        await self._rate(interaction, 5)

    async def _rate(self, interaction: discord.Interaction, stars: int):
        if self.rated:
            return await interaction.response.send_message("You already rated this ticket.", ephemeral=True)
        self.rated = True
        rating_channel = interaction.guild.get_channel(RATING_CHANNEL_ID)
        await rating_channel.send(f"New Ticket Rating\nUser: {self.user}\nStaff: {self.staff}\nRating: {stars} stars")
        await interaction.response.send_message("Thank you for your rating!", ephemeral=True)


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    channel = bot.get_channel(PANEL_CHANNEL_ID)
    embed = discord