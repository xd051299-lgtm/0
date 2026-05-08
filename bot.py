import discord
from discord.ext import commands
from discord import app_commands
import asyncio
from collections import defaultdict
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv

# Environment variables'ı yükle
load_dotenv()

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

# Kullanıcı mesaj geçmişini tutan sözlük
user_message_history = defaultdict(lambda: {"messages": [], "mute_count": 0})

# Ayarlar
SPAM_THRESHOLD = 3
BASE_MUTE_DURATION = 30
MUTE_MULTIPLIER = 2
MONITORED_CHANNEL_ID = None  # None = tüm kanallar

class SpamProtection:
    def __init__(self):
        self.spam_records = defaultdict(list)
    
    def add_message(self, user_id, content):
        user_message_history[user_id]["messages"].append(content)
        if len(user_message_history[user_id]["messages"]) > 10:
            user_message_history[user_id]["messages"].pop(0)
    
    def check_spam(self, user_id, content):
        messages = user_message_history[user_id]["messages"]
        
        if len(messages) >= SPAM_THRESHOLD:
            last_three = messages[-SPAM_THRESHOLD:]
            if all(msg == content for msg in last_three):
                return True
        return False
    
    def get_mute_duration(self, user_id):
        mute_count = user_message_history[user_id]["mute_count"]
        return BASE_MUTE_DURATION * (MUTE_MULTIPLIER ** mute_count)
    
    def increment_mute_count(self, user_id):
        user_message_history[user_id]["mute_count"] += 1
    
    def reset_user(self, user_id):
        user_message_history[user_id]["messages"] = []
        user_message_history[user_id]["mute_count"] = 0

spam_protection = SpamProtection()

@bot.event
async def on_ready():
    print(f'✅ {bot.user} olarak giriş yapıldı!')
    print(f'📊 Spam koruma sistemi aktif!')
    print(f'⚙️ Ayarlar: Eşik={SPAM_THRESHOLD}, Süre={BASE_MUTE_DURATION}s, Çarpan={MUTE_MULTIPLIER}x')
    
    # Bot komutlarını senkronize et
    try:
        synced = await bot.tree.sync()
        print(f"🔄 {len(synced)} komut senkronize edildi!")
    except Exception as e:
        print(f"❌ Komut senkronizasyon hatası: {e}")
    
    # Bot durumunu ayarla
    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="spam yapanları 👀"
        )
    )

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    
    # Belirli bir kanal ID'si varsa sadece o kanalı kontrol et
    if MONITORED_CHANNEL_ID and message.channel.id != MONITORED_CHANNEL_ID:
        await bot.process_commands(message)
        return
    
    user_id = message.author.id
    content = message.content
    
    # Mesajı geçmişe ekle
    spam_protection.add_message(user_id, content)
    
    # Spam kontrolü yap
    if spam_protection.check_spam(user_id, content):
        # Mute süresini hesapla
        mute_duration = spam_protection.get_mute_duration(user_id)
        
        # Kullanıcıyı sustur
        await mute_user(message.author, mute_duration, message.channel)
        
        # Spam mesajlarını sil
        await delete_spam_messages(message.channel, message.author, content)
        
        # Mute sayısını artır
        spam_protection.increment_mute_count(user_id)
        
        # Kullanıcıya DM gönder
        try:
            embed = discord.Embed(
                title="⏰ Susturuldunuz!",
                description=f"{message.guild.name} sunucusunda spam yaptığınız için susturuldunuz.",
                color=discord.Color.red()
            )
            embed.add_field(name="Sebep", value="Aynı mesajı art arda 3 kez göndermek", inline=False)
            embed.add_field(name="Süre", value=f"{mute_duration} saniye", inline=True)
            embed.add_field(name="Tekrar Sayısı", value=f"{user_message_history[user_id]['mute_count']}. kez", inline=True)
            embed.set_footer(text="Lütfen spam yapmayın!")
            
            await message.author.send(embed=embed)
        except:
            pass
    
    await bot.process_commands(message)

async def mute_user(member, duration, channel):
    try:
        timeout_until = discord.utils.utcnow() + timedelta(seconds=duration)
        await member.timeout(timeout_until, reason="Spam yapmak")
        
        embed = discord.Embed(
            title="🔇 Kullanıcı Susturuldu!",
            description=f"{member.mention} spam yaptığı için susturuldu.",
            color=discord.Color.orange()
        )
        embed.add_field(name="Süre", value=f"{duration} saniye", inline=True)
        embed.add_field(name="Tekrar Sayısı", value=f"{user_message_history[member.id]['mute_count'] + 1}. kez", inline=True)
        embed.set_footer(text=f"Spam Koruması • {datetime.now().strftime('%H:%M:%S')}")
        
        await channel.send(embed=embed, delete_after=10)
        
    except discord.Forbidden:
        print(f"❌ {member.name} susturulamadı! Yetki eksik.")
    except Exception as e:
        print(f"❌ Mute hatası: {e}")

async def delete_spam_messages(channel, member, content):
    try:
        deleted_count = 0
        async for message in channel.history(limit=10):
            if message.author == member and message.content == content:
                await message.delete()
                deleted_count += 1
                await asyncio.sleep(0.5)
        
        if deleted_count > 0:
            print(f"🗑️ {member.name} kullanıcısının {deleted_count} spam mesajı silindi.")
    except Exception as e:
        print(f"❌ Mesaj silme hatası: {e}")

# Slash Komutları
@bot.tree.command(name="spam_durum", description="Bir kullanıcının spam durumunu göster")
@app_commands.describe(member="Kontrol edilecek kullanıcı")
async def spam_durum(interaction: discord.Interaction, member: discord.Member):
    user_data = user_message_history[member.id]
    
    embed = discord.Embed(
        title=f"📊 {member.name} Spam Durumu",
        color=discord.Color.blue(),
        timestamp=datetime.now()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="Son Mesajlar", value=f"{len(user_data['messages'])} mesaj kayıtlı", inline=True)
    embed.add_field(name="Mute Sayısı", value=f"{user_data['mute_count']} kez", inline=True)
    
    if user_data['messages']:
        last_messages = "\n".join([f"• {msg[:50]}" for msg in user_data['messages'][-5:]])
        embed.add_field(name="Son 5 Mesaj", value=last_messages or "Mesaj yok", inline=False)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="spam_sifirla", description="Bir kullanıcının spam kaydını sıfırla")
@app_commands.describe(member="Kaydı sıfırlanacak kullanıcı")
@app_commands.default_permissions(administrator=True)
async def spam_sifirla(interaction: discord.Interaction, member: discord.Member):
    spam_protection.reset_user(member.id)
    
    embed = discord.Embed(
        title="✅ Spam Kaydı Sıfırlandı",
        description=f"{member.mention} kullanıcısının spam kaydı başarıyla sıfırlandı.",
        color=discord.Color.green(),
        timestamp=datetime.now()
    )
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="spam_ayarlar", description="Spam koruma ayarlarını göster")
@app_commands.default_permissions(administrator=True)
async def spam_ayarlar(interaction: discord.Interaction):
    embed = discord.Embed(
        title="⚙️ Spam Koruma Ayarları",
        color=discord.Color.gold(),
        timestamp=datetime.now()
    )
    embed.add_field(name="Spam Eşiği", value=f"{SPAM_THRESHOLD} mesaj", inline=True)
    embed.add_field(name="Başlangıç Mute Süresi", value=f"{BASE_MUTE_DURATION} saniye", inline=True)
    embed.add_field(name="Mute Çarpanı", value=f"{MUTE_MULTIPLIER}x", inline=True)
    
    if MONITORED_CHANNEL_ID:
        embed.add_field(name="İzlenen Kanal", value=f"<#{MONITORED_CHANNEL_ID}>", inline=False)
    else:
        embed.add_field(name="İzlenen Kanallar", value="Tüm kanallar", inline=False)
    
    embed.add_field(name="Bot Durumu", value="🟢 Aktif", inline=False)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="ping", description="Bot gecikmesini göster")
async def ping(interaction: discord.Interaction):
    latency = round(bot.latency * 1000)
    embed = discord.Embed(
        title="🏓 Pong!",
        description=f"Gecikme: `{latency}ms`",
        color=discord.Color.green() if latency < 100 else discord.Color.orange()
    )
    await interaction.response.send_message(embed=embed)

# Hata yönetimi
@bot.event
async def on_error(event, *args, **kwargs):
    print(f"❌ Hata oluştu: {event}")
    import traceback
    traceback.print_exc()

# Render için health check endpoint (isteğe bağlı)
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        self.wfile.write(b'Bot is running!')

def run_health_check():
    server = HTTPServer(('0.0.0.0', 10000), HealthCheckHandler)
    server.serve_forever()

# Botu başlat
if __name__ == "__main__":
    # Health check sunucusunu başlat
    health_thread = threading.Thread(target=run_health_check, daemon=True)
    health_thread.start()
    
    # Token'ı environment variable'dan al
    TOKEN = os.getenv('DISCORD_TOKEN')
    
    if not TOKEN:
        print("❌ HATA: DISCORD_TOKEN environment variable'ı bulunamadı!")
        print("Render'da Environment sekmesinden DISCORD_TOKEN ekleyin.")
        exit(1)
    
    print("🚀 Bot başlatılıyor...")
    bot.run(TOKEN)
