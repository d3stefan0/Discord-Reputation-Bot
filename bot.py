import discord
from discord.ext import commands
from discord import app_commands
import asyncio, json, os, random, string, datetime

DATA_FILE = "reps.json"
COOLDOWN_HOURS = 6
FOOTER = "play.AtomNetwork.org"

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix=None, intents=intents)

# ---------------- Helper functions ---------------- #
def load_data():
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE, "w", encoding="utf8") as f:
            json.dump({"reps": {}, "cooldowns": {}}, f)
    with open(DATA_FILE, "r", encoding="utf8") as f:
        return json.load(f)

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf8") as f:
        json.dump(data, f, indent=4)

def gen_unique_code(data):
    """
    Returns a unique 4-char alphanumeric code (A-Z + 0-9).
    """
    used = {r["code"] for reps in data.get("reps", {}).values() for r in reps}
    chars = string.ascii_uppercase + string.digits
    while True:
        code = ''.join(random.choices(chars, k=4))
        if code not in used:
            return code
# --------------------------------------------------- #

@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"✅ Bot is online as {bot.user}")

# ---------------- Message listener (+rep / -rep) ---------------- #
@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    content = message.content.strip()
    now = datetime.datetime.utcnow()
    data = load_data()

    if content.startswith(("+rep", "-rep")):
        if not message.mentions or len(content.split(maxsplit=2)) < 3:
            return await message.reply("Usage: `+rep @user reason` or `-rep @user reason`")

        target = message.mentions[0]
        reason = content.split(maxsplit=2)[2]
        giver_id, receiver_id = str(message.author.id), str(target.id)

        key = f"{giver_id}:{receiver_id}:{'pos' if content.startswith('+') else 'neg'}"
        last = data.get("cooldowns", {}).get(key)
        if last:
            diff = now - datetime.datetime.fromisoformat(last)
            if diff.total_seconds() < COOLDOWN_HOURS * 3600:
                return await message.reply(f"You must wait {COOLDOWN_HOURS} hours before giving another rep to this user.")

        entry = {
            "code": gen_unique_code(data),
            "from": giver_id,
            "to": receiver_id,
            "reason": reason,
            "positive": content.startswith("+"),
            "time": now.isoformat()
        }
        data.setdefault("reps", {}).setdefault(receiver_id, []).append(entry)
        data.setdefault("cooldowns", {})[key] = now.isoformat()
        save_data(data)

        embed = discord.Embed(
            title="Reputation",
            description=f"{message.author.mention} {'gave' if entry['positive'] else 'removed'} reputation to {target.mention}\n"
                        f"**Reason:** {reason}\n**Code:** `{entry['code']}`\n**Date:** <t:{int(now.timestamp())}:f>",
            color=discord.Color.green() if entry['positive'] else discord.Color.red()
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.set_footer(text=FOOTER)
        await message.channel.send(embed=embed)

    await bot.process_commands(message)

# ---------------- Slash Commands ---------------- #

@bot.tree.command(name="repdelete", description="Delete a rep by its code (Admin only)")
@app_commands.describe(code="4-char rep code")
@app_commands.checks.has_permissions(manage_guild=True)
async def repdelete(interaction: discord.Interaction, code: str):
    data = load_data()
    for uid, reps in data.get("reps", {}).items():
        for r in reps:
            if r["code"] == code:
                reps.remove(r)
                save_data(data)
                return await interaction.response.send_message(f"Rep `{code}` has been deleted.", ephemeral=True)
    await interaction.response.send_message("Rep not found.", ephemeral=True)

@bot.tree.command(name="repclear", description="Clear all reps of a user (Admin only)")
@app_commands.checks.has_permissions(manage_guild=True)
async def repclear(interaction: discord.Interaction, member: discord.Member):
    data = load_data()
    if str(member.id) in data.get("reps", {}):
        data["reps"].pop(str(member.id))
        save_data(data)
        await interaction.response.send_message(f"All reps for **{member.display_name}** have been cleared.", ephemeral=True)
    else:
        await interaction.response.send_message("This user has no reps.", ephemeral=True)

@bot.tree.command(name="reps", description="Show a user's rep history")
@app_commands.describe(member="User", page="Page number")
async def reps(interaction: discord.Interaction, member: discord.Member = None, page: int = 1):
    member = member or interaction.user
    data = load_data()
    records = data.get("reps", {}).get(str(member.id), [])
    if not records:
        return await interaction.response.send_message("This user has no reps.", ephemeral=True)

    page_size = 5
    pages = (len(records) + page_size - 1) // page_size
    page = max(1, min(page, pages))
    start = (page - 1) * page_size
    chunk = records[start:start + page_size]

    embed = discord.Embed(
        title=f"{member.display_name}'s Reps (Page {page}/{pages})",
        color=discord.Color.blurple()
    )
    for r in chunk:
        sign = "+" if r["positive"] else "-"
        ts = int(datetime.datetime.fromisoformat(r["time"]).timestamp())
        embed.add_field(
            name=f"{sign} {r['reason']} [`{r['code']}`]",
            value=f"<@{r['from']}> — <t:{ts}:f>",
            inline=False
        )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=FOOTER)
    await interaction.response.send_message(embed=embed)

@bot.command(name="reps")
async def total_reps(ctx, member: discord.Member = None):
    member = member or ctx.author
    data = load_data()
    total = sum(1 if r["positive"] else -1 for r in data.get("reps", {}).get(str(member.id), []))
    await ctx.send(f"**{member.display_name}** has total reputation: **{total}**")

@bot.tree.command(name="resetcooldown", description="Reset cooldowns for a user (Admin only)")
@app_commands.checks.has_permissions(manage_guild=True)
async def reset_cd(interaction: discord.Interaction, member: discord.Member):
    data = load_data()
    keys = [k for k in data.get("cooldowns", {}) if k.split(":")[0] == str(member.id) or k.split(":")[1] == str(member.id)]
    for k in keys:
        data["cooldowns"].pop(k, None)
    save_data(data)
    await interaction.response.send_message("Cooldown has been reset.", ephemeral=True)

@bot.tree.command(name="rep_leaderboard", description="Show top 10 users by reputation")
async def leaderboard(interaction: discord.Interaction):
    data = load_data()
    scores = {uid: sum(1 if r["positive"] else -1 for r in reps) for uid, reps in data.get("reps", {}).items()}
    top = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:10]

    embed = discord.Embed(title="🏆 Reputation Leaderboard", color=discord.Color.gold())
    for i, (uid, score) in enumerate(top, 1):
        user = interaction.guild.get_member(int(uid))
        embed.add_field(
            name=f"{i}. {user.display_name if user else uid}",
            value=f"Rep: **{score}**",
            inline=False
        )
    embed.set_footer(text=FOOTER)
    await interaction.response.send_message(embed=embed)

# ------------------------------------------------------------- #
bot.run("YOUR_BOT_TOKEN")
