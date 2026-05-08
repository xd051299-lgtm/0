import discord
from discord.ext import commands
from discord import app_commands
import asyncio
from collections import defaultdict
from datetime import datetime, timedelta
import os
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

# Kullanıcı verilerini tutan sözlük
user_data = defaultdict(lambda: {
    "messages": [],           # Son mesajlar (içerik kontrolü için)
    "spam_count": 0,          # Spam yapma sayısı
    "warnings": [],           # Uyarı rolleri ve zamanları
    "kicked": False           # Atıldı mı?
})

# Ayarlar
SPAM_THRESHOLD = 3  # Aynı mesaj kaç tekrarda işlem yapılacak
WARNING_DURATION_HOURS = 24  # Uyarılar kaç saat sonra kalkacak

# Mute Süreleri (saniye)
MUTE_TIMES = {
    1: 60,      # 1. spam: 60 saniye (1 dakika)
    2: 300,     # 2. spam: 300 saniye (5 dakika)
    3: 600,     # 3. spam: 600 saniye (10 dakika)
}

# Uyarı Rol ID'leri
WARNING_ROLES = {
    1: 1502303864047796274,  # 1. Uyarı Rol ID
    2: 1502303907630547015,  # 2. Uyarı Rol ID
    3: 1502303935573262376,  # 3. Uyarı Rol ID
}

# MUAF KANALLAR (Boş - sadece belirli kanal izleniyor)
EXEMPT_CHANNELS = [
]

# SADECE BU KANAL KONTROL EDİLİR
MONITORED_CHANNEL_ID = 1502287337835724830

# Bildirim kanalı (opsiyonel)
LOG_CHANNEL_ID = None  # None = bildirim yok

# Link regex pattern
LINK_PATTERN = re.compile(r'(https?://\S+|www\.\S+|discord\.gg/\S+|discord\.com/invite/\S+|discordapp\.com/invite/\S+)')

class AntiSpamSystem:
    def __init__(self):
        self.spam_records = defaultdict(list)
    
    def add_message(self, user_id, content):
        """Mesajı kaydet"""
        user_data[user_id]["messages"].append({
            "content": content,
            "time": datetime.now()
        })
        
        # Son 10 mesajı tut
        if len(user_data[user_id]["messages"]) > 10:
            user_data[user_id]["messages"].pop(0)
    
    def check_content_spam(self, user_id, content):
        """Aynı içerik spam kontrolü"""
        messages = user_data[user_id]["messages"]
        
        if len(messages) >= SPAM_THRESHOLD:
            last_three = [msg["content"] for msg in messages[-SPAM_THRESHOLD:]]
            if all(msg == content for msg in last_three):
                return True
        return False
    
    def check_link(self, content):
        """Mesajda link var mı kontrol et"""
        return bool(LINK_PATTERN.search(content))
    
    def get_spam_count(self, user_id):
        return user_data[user_id]["spam_count"]
    
    def increment_spam_count(self, user_id):
        user_data[user_id]["spam_count"] += 1
        return user_data[user_id]["spam_count"]
    
    def add_warning(self, user_id, warning_level):
        """Uyarı rolü ekle"""
        warning_info = {
            "level": warning_level,
            "role_id": WARNING_ROLES[warning_level],
            "given_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(hours=WARNING_DURATION_HOURS)
        }
        user_data[user_id]["warnings"].append(warning_info)
    
    def get_active_warnings(self, user_id):
        """Aktif uyarıları getir"""
        now = datetime.now()
        active_warnings = []
        
        for warning in user_data[user_id]["warnings"]:
            if warning["expires_at"] > now:
                active_warnings.append(warning)
            else:
                self.remove_warning_role(user_id, warning)
        
        user_data[user_id]["warnings"] = active_warnings
        return active_warnings
    
    def get_warning_count(self, user_id):
        """Aktif uyarı sayısı"""
        return len(self.get_active_warnings(user_id))
    
    def remove_warning_role(self, user_id, warning):
        """Uyarı rolünü kaldır"""
        asyncio.create_task(self._remove_role_async(user_id, warning["role_id"]))
    
    async def _remove_role_async(self, user_id, role_id):
        """Async rol kaldır"""
        try:
            for guild in bot.guilds:
                member = guild.get_member(user_id)
                if member:
                    role = guild.get_role(role_id)
                    if role and role in member.roles:
                        await member.remove_roles(role, reason="Uyarı süresi doldu")
                        print(f"✅ {member.name} kullanıcısından {role.name} rolü kaldırıldı.")
                    break
        except Exception as e:
            print(f"❌ Rol kaldırma hatası: {e}")
    
    async def check_warning_expiry(self):
        """Uyarı sürelerini kontrol et"""
        while True:
            await asyncio.sleep(60)
            
            for user_id, data in user_data.items():
                active_warnings = self.get_active_warnings(user_id)
                
                if data["kicked"] and len(active_warnings) == 0:
                    data["spam_count"] = 0
                    data["kicked"] = False
    
    def reset_user(self, user_id):
        """Kullanıcı kaydını sıfırla"""
        for warning in user_data[user_id]["warnings"]:
            asyncio.create_task(self._remove_role_async(user_id, warning["role_id"]))
        
        user_data[user_id] = {
            "messages": [],
            "spam_count": 0,
            "warnings": [],
            "kicked": False
        }
    
    def is_kicked(self, user_id):
        return user_data[user_id]["kicked"]
    
    def is_exempt_channel(self, channel_id):
        """Kanal muaf mı kontrol et"""
        return channel_id in EXEMPT_CHANNELS

anti_spam = AntiSpamSystem()

@bot.event
async def on_ready():
    print(f'✅ {bot.user} olarak giriş yapıldı!')
    print(f'📊 Spam + Link Koruma Sistemi aktif!')
    print(f'⚙️ Ayarlar:')
    print(f'   - Spam Eşiği: {SPAM_THRESHOLD} tekrar')
    print(f'   - Uyarı Süresi: {WARNING_DURATION_HOURS} saat')
    print(f'   - İzlenen Kanal: {MONITORED_CHANNEL_ID}')
    print(f'   - Link Engelleme: Aktif')
    
    # Bot GÖRÜNMEZ (offline) modda
    await bot.change_presence(
        status=discord.Status.invisible
    )
    
    # Komutları senkronize et
    try:
        synced = await bot.tree.sync()
        print(f"🔄 {len(synced)} komut senkronize edildi!")
    except Exception as e:
        print(f"❌ Komut senkronizasyon hatası: {e}")
    
    # Uyarı süresi kontrolünü başlat
    bot.loop.create_task(anti_spam.check_warning_expiry())
    print("⏰ Uyarı süresi kontrolü başlatıldı!")

@bot.event
async def on_message(message):
    if message.author.bot:
        return
    
    # MUAF KANAL KONTROLÜ
    if anti_spam.is_exempt_channel(message.channel.id):
        await bot.process_commands(message)
        return
    
    # SADECE BELİRLİ KANALI KONTROL ET
    if message.channel.id != MONITORED_CHANNEL_ID:
        await bot.process_commands(message)
        return
    
    user_id = message.author.id
    content = message.content
    
    # Link kontrolü - GÖRSEL HARİÇ
    has_link = anti_spam.check_link(content)
    has_attachment = len(message.attachments) > 0
    
    # Eğer mesajda link varsa ve sadece görsel değilse sil
    if has_link and not has_attachment:
        await message.delete()
        
        embed = discord.Embed(
            title="🔗 Link Engellendi!",
            description=f"{message.author.mention} bu kanalda link paylaşmak yasaktır!",
            color=discord.Color.red()
        )
        embed.set_footer(text="Sadece görsel paylaşabilirsiniz.")
        
        msg = await message.channel.send(embed=embed, delete_after=5)
        await bot.process_commands(message)
        return
    
    # Eğer mesajda hem link hem görsel varsa, linki sil ama görsel kalsın diye uyarı ver
    if has_link and has_attachment:
        await message.delete()
        
        embed = discord.Embed(
            title="🔗 Link Engellendi!",
            description=f"{message.author.mention} linkli mesaj silindi. Sadece görsel paylaşın!",
            color=discord.Color.red()
        )
        
        msg = await message.channel.send(embed=embed, delete_after=5)
        await bot.process_commands(message)
        return
    
    # Mesajı kaydet (spam kontrolü için)
    anti_spam.add_message(user_id, content)
    
    # İçerik spam kontrolü (aynı mesaj)
    is_spam = anti_spam.check_content_spam(user_id, content)
    
    # Spam tespit edildi mi?
    if is_spam:
        spam_count = anti_spam.increment_spam_count(user_id)
        
        # Spam mesajlarını sil
        await delete_spam_messages(message.channel, message.author, content)
        
        if spam_count <= 3:
            # Mute işlemi
            mute_duration = MUTE_TIMES[spam_count]
            await mute_user(message.author, mute_duration, message.channel, spam_count)
            
            # Uyarı rolü ver
            await give_warning_role(message.author, spam_count, message.guild)
            
            # Kullanıcıya DM gönder
            await send_dm_warning(message.author, spam_count, mute_duration, message.guild)
            
        elif spam_count >= 4:
            # 4. kez: Sunucudan at
            await kick_user_from_server(message.author, message.guild, message.channel)
            return
    
    await bot.process_commands(message)

async def mute_user(member, duration, channel, spam_count):
    """Kullanıcıyı sustur"""
    try:
        timeout_until = discord.utils.utcnow() + timedelta(seconds=duration)
        await member.timeout(timeout_until, reason=f"Spam - {spam_count}. ihlal")
        
        # Süreyi okunabilir formata çevir
        if duration < 60:
            time_str = f"{duration} saniye"
        elif duration < 3600:
            time_str = f"{duration // 60} dakika"
        else:
            time_str = f"{duration // 3600} saat"
        
        embed = discord.Embed(
            title="🔇 Kullanıcı Susturuldu!",
            description=f"{member.mention} aynı mesajı tekrar ettiği için susturuldu.",
            color=discord.Color.orange(),
            timestamp=datetime.now()
        )
        embed.add_field(name="İhlal Sayısı", value=f"{spam_count}. kez", inline=True)
        embed.add_field(name="Susturma Süresi", value=time_str, inline=True)
        embed.add_field(name="Uyarı Seviyesi", value=f"{'🔴' * spam_count}", inline=False)
        embed.set_footer(text=f"Toplam 3 uyarıda sunucudan atılırsınız!")
        
        msg = await channel.send(embed=embed)
        await asyncio.sleep(15)
        await msg.delete()
        
        # Log kanalına bildir
        await log_to_channel(member.guild, member, "susturuldu", spam_count, duration)
        
    except discord.Forbidden:
        print(f"❌ {member.name} susturulamadı! Yetki eksik.")
    except Exception as e:
        print(f"❌ Mute hatası: {e}")

async def give_warning_role(member, warning_level, guild):
    """Kullanıcıya uyarı rolü ver"""
    try:
        role_id = WARNING_ROLES[warning_level]
        role = guild.get_role(role_id)
        
        if role is None:
            print(f"❌ Uyarı rolü bulunamadı! ID: {role_id}")
            return
        
        # Uyarıyı kaydet
        anti_spam.add_warning(member.id, warning_level)
        
        # Önceki uyarı rollerini kaldır
        active_warnings = anti_spam.get_active_warnings(member.id)
        for warning in active_warnings:
            if warning["level"] < warning_level:
                old_role = guild.get_role(warning["role_id"])
                if old_role and old_role in member.roles:
                    await member.remove_roles(old_role, reason=f"Yeni uyarı: {warning_level}. seviye")
        
        # Yeni uyarı rolünü ver
        await member.add_roles(role, reason=f"Spam - {warning_level}. uyarı")
        
        print(f"✅ {member.name} kullanıcısına {warning_level}. uyarı rolü verildi.")
        
    except discord.Forbidden:
        print(f"❌ {member.name} kullanıcısına rol verilemedi! Yetki eksik.")
    except Exception as e:
        print(f"❌ Rol verme hatası: {e}")

async def kick_user_from_server(member, guild, channel):
    """Kullanıcıyı sunucudan at"""
    try:
        await member.kick(reason="3 uyarı sonrası spam yapmaya devam etti")
        
        user_data[member.id]["kicked"] = True
        
        embed = discord.Embed(
            title="🚫 Kullanıcı Sunucudan Atıldı!",
            description=f"{member.mention} spam yapmaya devam ettiği için sunucudan atıldı.",
            color=discord.Color.dark_red(),
            timestamp=datetime.now()
        )
        embed.add_field(name="Toplam İhlal", value="4 kez", inline=True)
        embed.add_field(name="Sebep", value="3 uyarıya rağmen spam yapmaya devam etti", inline=False)
        
        await channel.send(embed=embed)
        
        # Kullanıcıya DM gönder
        try:
            dm_embed = discord.Embed(
                title="🚫 Sunucudan Atıldınız!",
                description=f"**{guild.name}** sunucusundan spam yapmaya devam ettiğiniz için atıldınız.",
                color=discord.Color.red()
            )
            dm_embed.add_field(name="Sebep", value="3 uyarıya rağmen spam yapmaya devam etmek", inline=False)
            dm_embed.add_field(name="Ne zaman dönebilirsiniz?", value=f"Uyarılarınızın süresi dolduğunda ({WARNING_DURATION_HOURS} saat)", inline=False)
            await member.send(embed=dm_embed)
        except:
            pass
        
        await log_to_channel(guild, member, "atıldı", 4)
        
    except discord.Forbidden:
        await channel.send(f"❌ {member.mention} kullanıcısı atılamadı! Yetki eksik.")
    except Exception as e:
        print(f"❌ Kick hatası: {e}")

async def send_dm_warning(member, spam_count, mute_duration, guild):
    """Kullanıcıya DM ile uyarı gönder"""
    try:
        if spam_count <= 3:
            if mute_duration < 60:
                time_str = f"{mute_duration} saniye"
            elif mute_duration < 3600:
                time_str = f"{mute_duration // 60} dakika"
            else:
                time_str = f"{mute_duration // 3600} saat"
            
            embed = discord.Embed(
                title="⚠️ Uyarı!",
                description=f"**{guild.name}** sunucusunda aynı mesajı tekrarladınız.",
                color=discord.Color.yellow()
            )
            embed.add_field(name="İhlal Sayısı", value=f"{spam_count}/3", inline=True)
            embed.add_field(name="Susturma Süresi", value=time_str, inline=True)
            embed.add_field(name="Uyarı Seviyesi", value=f"{'🔴' * spam_count}", inline=False)
            
            if spam_count == 3:
                embed.add_field(
                    name="⚠️ DİKKAT!", 
                    value="Bu son uyarınız! Bir daha spam yaparsanız sunucudan atılacaksınız!", 
                    inline=False
                )
                embed.color = discord.Color.red()
            
            embed.set_footer(text=f"Uyarılar {WARNING_DURATION_HOURS} saat sonra kalkar")
            
            await member.send(embed=embed)
    except:
        pass

async def delete_spam_messages(channel, member, content):
    """Aynı içerikli spam mesajlarını sil"""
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

async def log_to_channel(guild, member, action, spam_count, duration=None):
    """Log kanalına bildirim gönder"""
    if LOG_CHANNEL_ID:
        channel = guild.get_channel(LOG_CHANNEL_ID)
        if channel:
            embed = discord.Embed(
                title=f"📋 Spam Koruması - {action.title()}",
                color=discord.Color.blue() if action == "susturuldu" else discord.Color.dark_red(),
                timestamp=datetime.now()
            )
            embed.add_field(name="Kullanıcı", value=f"{member.mention} ({member.name})", inline=True)
            embed.add_field(name="İhlal", value=f"{spam_count}. kez", inline=True)
            
            if duration:
                embed.add_field(name="Süre", value=f"{duration} saniye", inline=True)
            
            await channel.send(embed=embed)

# Slash Komutları
@bot.tree.command(name="uyari_durum", description="Bir kullanıcının uyarı durumunu göster")
@app_commands.describe(member="Kontrol edilecek kullanıcı")
async def uyari_durum(interaction: discord.Interaction, member: discord.Member):
    active_warnings = anti_spam.get_active_warnings(member.id)
    spam_count = anti_spam.get_spam_count(member.id)
    
    embed = discord.Embed(
        title=f"📊 {member.name} Uyarı Durumu",
        color=discord.Color.blue(),
        timestamp=datetime.now()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="Spam İhlali", value=f"{spam_count} kez", inline=True)
    embed.add_field(name="Aktif Uyarı", value=f"{len(active_warnings)}/3", inline=True)
    
    if active_warnings:
        warning_info = ""
        for w in active_warnings:
            remaining = w["expires_at"] - datetime.now()
            hours = remaining.seconds // 3600
            minutes = (remaining.seconds % 3600) // 60
            warning_info += f"• {w['level']}. Uyarı - {hours}s {minutes}dk kaldı\n"
        embed.add_field(name="Uyarı Detayları", value=warning_info, inline=False)
    else:
        embed.add_field(name="Durum", value="✅ Aktif uyarı yok", inline=False)
    
    if user_data[member.id]["kicked"]:
        embed.add_field(name="⚠️ Not", value="Bu kullanıcı daha önce atılmış!", inline=False)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="uyari_sifirla", description="Bir kullanıcının tüm uyarılarını sıfırla")
@app_commands.describe(member="Uyarıları sıfırlanacak kullanıcı")
@app_commands.default_permissions(administrator=True)
async def uyari_sifirla(interaction: discord.Interaction, member: discord.Member):
    anti_spam.reset_user(member.id)
    
    embed = discord.Embed(
        title="✅ Uyarılar Sıfırlandı",
        description=f"{member.mention} kullanıcısının tüm uyarıları ve ihlal kaydı sıfırlandı.",
        color=discord.Color.green(),
        timestamp=datetime.now()
    )
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="spam_ayarlar", description="Spam koruma ayarlarını göster")
@app_commands.default_permissions(administrator=True)
async def spam_ayarlar(interaction: discord.Interaction):
    embed = discord.Embed(
        title="⚙️ Spam + Link Koruma Ayarları",
        color=discord.Color.gold(),
        timestamp=datetime.now()
    )
    embed.add_field(name="Spam Eşiği", value=f"{SPAM_THRESHOLD} tekrar", inline=True)
    embed.add_field(name="Uyarı Süresi", value=f"{WARNING_DURATION_HOURS} saat", inline=True)
    embed.add_field(name="Link Engelleme", value="✅ Aktif", inline=True)
    
    mute_info = ""
    mute_info += f"1. İhlal: {MUTE_TIMES[1]} saniye (1 dk) + 1. Uyarı\n"
    mute_info += f"2. İhlal: {MUTE_TIMES[2]} saniye (5 dk) + 2. Uyarı\n"
    mute_info += f"3. İhlal: {MUTE_TIMES[3]} saniye (10 dk) + 3. Uyarı\n"
    mute_info += f"4. İhlal: Sunucudan Atılma 🚫"
    embed.add_field(name="Ceza Sistemi", value=mute_info, inline=False)
    
    embed.add_field(name="İzlenen Kanal", value=f"<#{MONITORED_CHANNEL_ID}>", inline=False)
    embed.add_field(name="Not", value="Linkler silinir, görseller silinmez", inline=False)
    embed.add_field(name="Bot Durumu", value="⚫ Görünmez (Offline)", inline=False)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="muaf_ekle", description="Spam korumasından muaf kanal ekle")
@app_commands.describe(channel="Muaf tutulacak kanal")
@app_commands.default_permissions(administrator=True)
async def muaf_ekle(interaction: discord.Interaction, channel: discord.TextChannel):
    if channel.id not in EXEMPT_CHANNELS:
        EXEMPT_CHANNELS.append(channel.id)
        embed = discord.Embed(
            title="✅ Kanal Muafiyete Eklendi",
            description=f"{channel.mention} kanalı artık spam korumasından muaf.",
            color=discord.Color.green()
        )
    else:
        embed = discord.Embed(
            title="⚠️ Zaten Muaf",
            description=f"{channel.mention} kanalı zaten muaf listesinde.",
            color=discord.Color.yellow()
        )
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="muaf_kaldir", description="Spam koruması muafiyetini kaldır")
@app_commands.describe(channel="Muafiyeti kaldırılacak kanal")
@app_commands.default_permissions(administrator=True)
async def muaf_kaldir(interaction: discord.Interaction, channel: discord.TextChannel):
    if channel.id in EXEMPT_CHANNELS:
        EXEMPT_CHANNELS.remove(channel.id)
        embed = discord.Embed(
            title="✅ Muafiyet Kaldırıldı",
            description=f"{channel.mention} kanalı artık spam korumasına tabi.",
            color=discord.Color.green()
        )
    else:
        embed = discord.Embed(
            title="⚠️ Muaf Değil",
            description=f"{channel.mention} kanalı zaten muaf listede değil.",
            color=discord.Color.yellow()
        )
    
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

# Health check için
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'OK')

def run_health():
    server = HTTPServer(('0.0.0.0', 10000), HealthHandler)
    server.serve_forever()

if __name__ == "__main__":
    # Health check başlat
    threading.Thread(target=run_health, daemon=True).start()
    
    TOKEN = os.getenv('DISCORD_TOKEN')
    if not TOKEN:
        print("❌ DISCORD_TOKEN bulunamadı!")
        exit(1)
    
    print("🚀 Spam + Link Koruma Botu başlatılıyor...")
    bot.run(TOKEN)
