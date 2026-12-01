import asyncio
import logging
import signal
import subprocess
from datetime import datetime
from enum import Enum
from json import load
from os import getenv
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytz

if TYPE_CHECKING:
    from types import FrameType
    from typing import Any, Optional

import discord
from discord import app_commands, ui
from discord.ext import commands

#Set up logging using a handler to print to standard system error output
handler = logging.StreamHandler()
logger = logging.Logger("Server_Status")
logger.setLevel(logging.INFO)
logger.addHandler(handler)

class CustomColours(Enum):
    STATUS_MESSAGE = discord.Colour.from_rgb(43, 101, 181)
    WARNING_MESSAGE = discord.Colour.from_rgb(240, 207, 39)
    ERROR_MESSAGE = discord.Colour.from_rgb(204, 11, 11)
    OUTPUT_MESSAGE = discord.Colour.from_rgb(40, 9, 218)

class CommandOutputType(Enum):
    WARNING = "warning(s) were noted"
    ERROR = "error(s) occurred"

with Path("src/config.json").open() as file:
    config_file : dict[str, Any] = load(file)

#Adds a handler to deal with the sigterm sent by the kill command
def sigterm_handler(signum : int, frame: Optional[FrameType]) -> None:
    print(f"Received Signal {signum}")
    asyncio.run(bot.close())

signal.signal(signal.SIGTERM, sigterm_handler)


#Gets the guild ID from the env file, raises error if missing
guild_id = getenv("GUILD_ID")
if guild_id is None: raise KeyError("Missing GUILD_ID env")
guild = discord.Object(int(guild_id))

#Gets the bot token from the env file, raises error if missing
bot_token = getenv("BOT_TOKEN")
if bot_token is None: raise KeyError("Missing BOT_TOKEN env")


class Message(ui.LayoutView):
    def __init__(self, title : str, message: str, message_type : str, colour : discord.Colour):
        super().__init__(timeout=None)
        body = ui.Container(accent_colour=colour)
        body.add_item(ui.TextDisplay(content=("# " + title)))
        body.add_item(ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        body.add_item(ui.TextDisplay(content=message))
        message_time = datetime.now().strftime('%d/%m/%y - %H:%M:%S')
        body.add_item(ui.TextDisplay(content=("-# " + message_type + " • " + message_time)))
        self.add_item(body)


class Connection_Message(Message):
    def __init__(self, title: str, message: str, message_type: str):
        super().__init__(title, message, message_type, CustomColours.STATUS_MESSAGE.value)

class Command_Message(Message):
    def __init__(self, command : str, output : list[str], output_type : CommandOutputType, colour: discord.Colour):
        message_type = "Command " + output_type.name.capitalize()
        opening_line = f"While executing the above command the following {output_type.value}:\n"
        for i in range(len(output)):
            output_line = output[i]
            output[i] = "- " + output_line
        message = opening_line + "\n".join(output)
        super().__init__(command, message, message_type, colour)


class Command_Output(Message):
    def __init__(self, command:str, message: str):
        super().__init__(command, message, "Command Response", CustomColours.OUTPUT_MESSAGE.value)


class Command_Warning(Command_Message):
    def __init__(self, command: str, warnings: list[str]):
        super().__init__(command, warnings, CommandOutputType.WARNING, CustomColours.WARNING_MESSAGE.value)


class Command_Error(Command_Message):
    def __init__(self, command: str, errors: list[str]):
        super().__init__(command, errors, CommandOutputType.ERROR, CustomColours.ERROR_MESSAGE.value)



#The main bot class
class Server_Status_Bot(commands.Bot):

    def __init__(self, notification_channel_id : int, guild : discord.Object) -> None:
        #Sets the bot permissions to be the required integer and adds !! as a command prefix
        intents = discord.Intents().default()
        intents.message_content=True
        self.guild = guild
        self.notification_channel_id = notification_channel_id
        super().__init__(command_prefix=commands.when_mentioned_or("!!"),intents=intents)


    #When the bot has loaded log this and then try to sync commands with the specified guild
    async def setup_hook(self) -> None:
        logger.info("Logged in as %s", self.user)

        try:
            global_commands_list = self.tree.get_commands()
            if len(global_commands_list) != 0:
                global_command_names = []
                for i in global_commands_list: global_command_names.append(i.name)
                logger.info("Commands present in Test Guild")
                logger.info("Attempting to sync %s commands globally\n%s", len(global_commands_list), "\n".join(global_command_names))
                synced_global = await self.tree.sync()
                logger.info("Synced %s commands with all guilds", len(synced_global))
            else:
                logger.info("No Global Commands")

            #self.tree.copy_global_to(guild=self.guild)

            test_commands_list  = self.tree.get_commands(guild=self.guild)
            if len(test_commands_list) != 0:
                test_command_names = []
                for i in test_commands_list: test_command_names.append(i.name)
                logger.info("Commands present in Test Guild")
                logger.info("Attempting to sync %s commands with Test Guild\n%s", len(test_commands_list), "\n".join(test_command_names))
                synced_test = await self.tree.sync(guild=self.guild)
                logger.info("Synced %s commands with server %s", len(synced_test), self.guild.id)
            else:
                logger.info("No Test Commands")

        except Exception as e:
            logger.error(e)

        notification_channel = await self.fetch_channel(self.notification_channel_id)
        if notification_channel is None: raise ValueError("No notification channel given")
        if not(isinstance(notification_channel , discord.channel.TextChannel)): raise ValueError("Notification Channel must be a normal text channel")
        self.notification_channel = notification_channel

        return await super().setup_hook()

    async def on_ready(self) -> None:
        await self.notification_channel.send(view=Message("Sever Status", "Server Status Bot successfully connected to discord", "Connection Update", CustomColours.STATUS_MESSAGE.value))

    async def close(self) -> None:
        await self.notification_channel.send(view=Message("Sever Status", "Server Status Bot shutting down", "Connection Update", CustomColours.STATUS_MESSAGE.value))
        return await super().close()



bot = Server_Status_Bot(config_file["notification_channel"], guild)

@bot.tree.command(name="check_local_connection",description="Pings the IP address in the config file to check if the local LAN is connected properly")
async def check_local_connection(interaction : discord.Interaction) -> None:
    logger.info("Check Local Connection Triggered, checking local connection")
    await interaction.response.defer()
    ping = subprocess.Popen(["ping",config_file["ping_ip"]], stdout=subprocess.PIPE, text=True)
    await asyncio.sleep(10)
    ping.terminate()
    await asyncio.sleep(2)
    assert ping.stdout is not None
    output = ping.stdout.readlines()
    j = -1
    for i in range(len(output)):
        if output[i].find("---") != -1:
            j = i + 1
            break
    if j == -1:
        logger.error("Ping Command Failed, Expected Identifier Not Found")
        logger.error("Command Output Follows: %s" , output)
        await interaction.followup.send(view=Command_Error("Check Local Connection", ["Usage of Ping Command Failed, Expected Successful command identifier not found"]))
        return
    info_line = output[j]
    stat_line = output[j+1]

    warning_messages : list[str] = []

    info_data = info_line.split(", ") #w packets transmitted, x received, y% packet loss, time zms
    info : dict[str,int]= {}
    info["transmitted"] = int(info_data[0].split(" ")[0])
    info["received"] = int(info_data[1].split(" ")[0])
    info["loss"] = int(info_data[2].split(" ")[0].strip("%"))
    info["time"] = int(info_data[3].split(" ")[-1].strip("ms"))


    stat_data = stat_line.split("=")[1].strip("ms").split("/") #rtt min/avg/max/mdev = w/x/y/z ms
    stats : dict[str,float] = {}
    stats["min"] = float(stat_data[0])
    stats["avg"] = float(stat_data[1])
    stats["max"] = float(stat_data[2])
    stats["mdev"] = float(stat_data[3])


    if info["loss"] > 25:
        warning_messages.append(f"Significant packet loss: {info['loss']}%")
    if stats["min"] > 0.7 or stats["max"] > 1.5 or stats["avg"] > 1.0:
        warning_messages.append(f"Abnormal response time: Max={stats['max']}, Min={stats['min']}, Avg={stats['avg']}")
    if info["transmitted"] < 4:
        warning_messages.append(f"Minimal Packets sent ({info['transmitted']}) data may be unreliable")

    await interaction.followup.send(view=Command_Output("Check Local Connection","Connection is up and running"))
    logger.info("Successful check of local connection")

    if len(warning_messages) > 0:
        logger.warning("Problems Checking Local connection")
        logger.warning("Warnings as follows \n%s", "\n".join(warning_messages))
        await interaction.followup.send(view=Command_Warning("Check Local Connection",warning_messages))

    return


@bot.tree.command(name="get_time",description="Gets the local time according to the Pi")
async def get_time(interaction: discord.Interaction) -> None:
    logger.info("Get Time triggered, getting system time")
    await interaction.response.send_message(view=Command_Output("Get_Time",datetime.now(pytz.timezone("Europe/London")).strftime("%H:%M:%S:%f %z")))
    return


@bot.tree.command(name="get_container_info", description="Gets the information from all of the currently running containers on the Server", guild=bot.guild)
async def get_container_info(interaction: discord.Interaction) -> None:
    logger.info("Get Container Info triggered, getting container info")
    await interaction.followup.send("Hello")
    return

bot.run(token=bot_token, log_handler=handler)

