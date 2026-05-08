@bot.tree.command(name="test_spam", description="Spam sistemini test et")
@app_commands.default_permissions(administrator=True)
async def test_spam(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🧪 Spam Sistemi Testi",
        color=discord.Color.blue()
    )
    
    # Kanal kontrolü
    embed.add_field(name="İzlenen Kanal", value=f"<#{MONITORED_CHANNEL_ID}>", inline=False)
    embed.add_field(name="Bu Kanal", value=f"<#{interaction.channel.id}>", inline=False)
    embed.add_field(name="Eşleşiyor mu?", value="✅" if interaction.channel.id == MONITORED_CHANNEL_ID else "❌", inline=False)
    
    # Uyarı rolleri kontrolü
    for level, role_id in WARNING_ROLES.items():
        role = interaction.guild.get_role(role_id)
        if role:
            embed.add_field(name=f"{level}. Uyarı Rolü", value=f"{role.name} ✅", inline=True)
        else:
            embed.add_field(name=f"{level}. Uyarı Rolü", value=f"Bulunamadı ❌", inline=True)
    
    # Bot yetkileri
    bot_member = interaction.guild.get_member(bot.user.id)
    perms = bot_member.guild_permissions
    embed.add_field(name="Timeout Yetkisi", value="✅" if perms.moderate_members else "❌", inline=True)
    embed.add_field(name="Mesaj Silme", value="✅" if perms.manage_messages else "❌", inline=True)
    embed.add_field(name="Rol Yönetimi", value="✅" if perms.manage_roles else "❌", inline=True)
    
    await interaction.response.send_message(embed=embed)
