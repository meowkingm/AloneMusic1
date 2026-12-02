#
# Copyright (C) 2021-2022 by TheAloneteam@Github, < https://github.com/TheAloneTeam >.
# This file is part of < https://github.com/TheAloneTeam/AloneMusic > project,
# and is released under the "GNU v3.0 License Agreement".
# Please see < https://github.com/TheAloneTeam/AloneMusic/blob/master/LICENSE >
#
# All rights reserved.
import asyncio
import os
from datetime import datetime, timedelta

from pyrogram import Client
from pyrogram.raw import functions, types
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from rtgcalls import (
    AudioConfig,
    GroupCallNotFoundError,
    PyrogramAdapter,
    RTgCalls,
    RTgCallsConfig,
    RTgCallsError,
    TransportError,
    VideoConfig,
)

import config
from AloneMusic import LOGGER, YouTube, app
from AloneMusic.misc import db
from AloneMusic.utils.database import (
    add_active_chat,
    add_active_video_chat,
    get_lang,
    get_loop,
    group_assistant,
    is_autoend,
    music_on,
    remove_active_chat,
    remove_active_video_chat,
    set_loop,
)
from AloneMusic.utils.errors import capture_internal_err
from AloneMusic.utils.exceptions import AssistantErr
from AloneMusic.utils.formatters import check_duration, seconds_to_min, speed_converter
from AloneMusic.utils.inline.play import stream_markup
from AloneMusic.utils.stream.autoclear import auto_clean
from AloneMusic.utils.thumbnails import get_thumb
from strings import get_string


async def delete_old_message(chat_id: int):
    try:
        old = db.get(chat_id, [{}])[0].get("mystic")
        if old:
            await old.delete()
    except:
        pass


autoend = {}
counter = {}


async def _clear_(chat_id: int):
    db[chat_id] = []
    await remove_active_video_chat(chat_id)
    await remove_active_chat(chat_id)


def _parse_seek_seconds(to_seek: str | int | float) -> float:
    if isinstance(to_seek, (int, float)):
        return float(to_seek)
    parts = [float(p) for p in str(to_seek).strip().split(":")]
    total = 0.0
    for part in parts:
        total = total * 60.0 + part
    return total


class Call:
    def __init__(self):
        rtg_config = RTgCallsConfig(
            audio=AudioConfig(),
            video=VideoConfig(),
        )

        self.userbot1 = Client(
            name="AloneMusic1",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING1),
        )
        self.one = RTgCalls(PyrogramAdapter(self.userbot1), config=rtg_config)

        self.userbot2 = Client(
            name="AloneMusic2",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING2),
        )
        self.two = RTgCalls(PyrogramAdapter(self.userbot2), config=rtg_config)

        self.userbot3 = Client(
            name="AloneMusic3",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING3),
        )
        self.three = RTgCalls(PyrogramAdapter(self.userbot3), config=rtg_config)

        self.userbot4 = Client(
            name="AloneMusic4",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING4),
        )
        self.four = RTgCalls(PyrogramAdapter(self.userbot4), config=rtg_config)

        self.userbot5 = Client(
            name="AloneMusic5",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING5),
        )
        self.five = RTgCalls(PyrogramAdapter(self.userbot5), config=rtg_config)

        self._userbots: dict[RTgCalls, Client] = {
            self.one: self.userbot1,
            self.two: self.userbot2,
            self.three: self.userbot3,
            self.four: self.userbot4,
            self.five: self.userbot5,
        }

    async def _play_on_assistant(
        self,
        client: RTgCalls,
        chat_id: int,
        source: str,
        *,
        video: bool = False,
        seek_seconds: float = 0.0,
        speed: float = 1.0,
    ):
        if chat_id not in client.active_calls:
            await client.join_group_call(
                chat_id,
                video_stopped=not video,
                create_if_missing=False,
            )
        await client.play(
            chat_id=chat_id,
            source=source,
            include_video=video,
            seek_seconds=seek_seconds,
            speed=speed,
        )

    async def _get_participant_count(self, assistant: RTgCalls, chat_id: int) -> int:
        userbot = self._userbots.get(assistant)
        if userbot is None:
            return 0
        try:
            call_info = await assistant._adapter.get_group_call(chat_id)
            if call_info is None:
                return 0
            res = await userbot.invoke(
                functions.phone.GetGroupParticipants(
                    call=types.InputGroupCall(
                        id=call_info.call_id,
                        access_hash=call_info.access_hash,
                    ),
                    ids=[],
                    sources=[],
                    offset="",
                    limit=100,
                )
            )
            return int(getattr(res, "count", len(getattr(res, "participants", []))))
        except Exception:
            return 0

    @capture_internal_err
    async def pause_stream(self, chat_id: int):
        await delete_old_message(chat_id)
        assistant = await group_assistant(self, chat_id)
        await assistant.pause(chat_id)

    @capture_internal_err
    async def resume_stream(self, chat_id: int):
        await delete_old_message(chat_id)
        assistant = await group_assistant(self, chat_id)
        await assistant.resume(chat_id)

    @capture_internal_err
    async def stop_stream(self, chat_id: int):
        await delete_old_message(chat_id)
        assistant = await group_assistant(self, chat_id)
        try:
            await _clear_(chat_id)
            await assistant.leave_call(chat_id)
        except Exception:
            pass

    @capture_internal_err
    async def stop_stream_force(self, chat_id: int):
        for string, client in [
            (config.STRING1, self.one),
            (config.STRING2, self.two),
            (config.STRING3, self.three),
            (config.STRING4, self.four),
            (config.STRING5, self.five),
        ]:
            if not string:
                continue
            try:
                await client.leave_call(chat_id)
            except Exception:
                pass
        try:
            await _clear_(chat_id)
        except Exception:
            pass

    @capture_internal_err
    async def speedup_stream(self, chat_id: int, file_path, speed, playing):
        assistant = await group_assistant(self, chat_id)
        if str(db[chat_id][0]["file"]) != str(file_path):
            raise AssistantErr("Umm")
        await assistant.set_speed(chat_id, float(speed))
        if str(db[chat_id][0]["file"]) == str(file_path):
            exis = (playing[0]).get("old_dur")
            if not exis:
                db[chat_id][0]["old_dur"] = db[chat_id][0]["dur"]
                db[chat_id][0]["old_second"] = db[chat_id][0]["seconds"]
            played, con_seconds = speed_converter(playing[0]["played"], speed)
            db[chat_id][0]["played"] = con_seconds
            db[chat_id][0]["speed"] = speed

    async def force_stop_stream(self, chat_id: int):
        await delete_old_message(chat_id)
        assistant = await group_assistant(self, chat_id)
        try:
            check = db.get(chat_id)
            check.pop(0)
        except Exception:
            pass
        await remove_active_video_chat(chat_id)
        await remove_active_chat(chat_id)
        try:
            await assistant.leave_call(chat_id)
        except Exception:
            pass

    @capture_internal_err
    async def skip_stream(
        self,
        chat_id: int,
        link: str,
        video: bool | str | None = None,
        image: bool | str | None = None,
    ):
        assistant = await group_assistant(self, chat_id)
        await self._play_on_assistant(assistant, chat_id, link, video=bool(video))

    @capture_internal_err
    async def seek_stream(self, chat_id, file_path, to_seek, duration, mode):
        assistant = await group_assistant(self, chat_id)
        await assistant.seek(chat_id, _parse_seek_seconds(to_seek))

    @capture_internal_err
    async def stream_call(self, link):
        try:
            assistant = await group_assistant(self, config.LOGGER_ID)
            await self._play_on_assistant(assistant, config.LOGGER_ID, link, video=True)
            await asyncio.sleep(0.2)
            try:
                await assistant.leave_call(config.LOGGER_ID)
            except Exception:
                pass
        except (TimeoutError, asyncio.TimeoutError):
            pass
        except Exception:
            pass

    @capture_internal_err
    async def join_call(
        self,
        chat_id: int,
        original_chat_id: int,
        link,
        video: bool | str | None = None,
        image: bool | str | None = None,
    ):
        assistant = await group_assistant(self, chat_id)
        language = await get_lang(chat_id)
        _ = get_string(language)
        try:
            await self._play_on_assistant(assistant, chat_id, link, video=bool(video))
        except GroupCallNotFoundError:
            raise AssistantErr(_["call_8"])
        except (TransportError, RTgCallsError):
            raise AssistantErr(_["call_10"])
        except (TimeoutError, asyncio.TimeoutError):
            raise AssistantErr(_["call_10"])
        except Exception:
            raise AssistantErr(_["call_10"])
        await add_active_chat(chat_id)
        await music_on(chat_id)
        if video:
            await add_active_video_chat(chat_id)
        if await is_autoend():
            counter[chat_id] = {}
            users = await self._get_participant_count(assistant, chat_id)
            if users == 1:
                autoend[chat_id] = datetime.now() + timedelta(minutes=1)

    @capture_internal_err
    async def change_stream(self, client: RTgCalls, chat_id: int):
        await delete_old_message(chat_id)
        check = db.get(chat_id)
        popped = None
        loop = await get_loop(chat_id)
        try:
            if loop == 0:
                popped = check.pop(0)
            else:
                loop = loop - 1
                await set_loop(chat_id, loop)
            await auto_clean(popped)
            if not check:
                await _clear_(chat_id)
                try:
                    buttons = InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "✙ ʌᴅᴅ ϻє вᴧʙʏ ✙",
                                    url=f"https://t.me/{app.username}?startgroup=true",
                                ),
                                InlineKeyboardButton(
                                    "⋞ ᴄʟᴏsє ⋟", callback_data="close_message"
                                ),
                            ]
                        ]
                    )
                    await app.send_message(
                        chat_id,
                        "🎵 𝐓ʜᴇ 𝐐ᴜᴇᴜᴇ 𝐇ᴀs 𝐅ɪɴɪsʜᴇᴅ. 𝐔sᴇ /play 𝐓ᴏ 𝐀ᴅᴅ 𝐌ᴏʀᴇ 𝐒ᴏɴɢs!!",
                        reply_markup=buttons,
                    )
                except:
                    pass
                return await client.leave_call(chat_id)
        except Exception:
            try:
                await _clear_(chat_id)
                try:
                    buttons = InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    "✙ ʌᴅᴅ ϻє вᴧʙʏ ✙",
                                    url=f"https://t.me/{app.username}?startgroup=true",
                                ),
                                InlineKeyboardButton(
                                    "⋞ ᴄʟᴏsє ⋟", callback_data="close_message"
                                ),
                            ]
                        ]
                    )
                    await app.send_message(
                        chat_id,
                        "🎵 𝐓ʜᴇ 𝐐ᴜᴇᴜᴇ 𝐇ᴀs 𝐅ɪɴɪsʜᴇᴅ. 𝐔sᴇ /play 𝐓ᴏ 𝐀ᴅᴅ 𝐌ᴏʀᴇ 𝐒ᴏɴɢs!!",
                        reply_markup=buttons,
                    )
                except:
                    pass
                return await client.leave_call(chat_id)
            except Exception:
                return
        queued = check[0]["file"]
        language = await get_lang(chat_id)
        _ = get_string(language)
        title = (check[0]["title"]).title()
        user = check[0]["by"]
        original_chat_id = check[0]["chat_id"]
        streamtype = check[0]["streamtype"]
        videoid = check[0]["vidid"]
        db[chat_id][0]["played"] = 0
        exis = (check[0]).get("old_dur")
        if exis:
            db[chat_id][0]["dur"] = exis
            db[chat_id][0]["seconds"] = check[0]["old_second"]
            db[chat_id][0]["speed_path"] = None
            db[chat_id][0]["speed"] = 1.0
        video = str(streamtype) == "video"
        if "live_" in queued:
            n, link = await YouTube.video(videoid, True)
            if n == 0:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            try:
                await self._play_on_assistant(client, chat_id, link, video=video)
            except Exception:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            img = await get_thumb(
                videoid,
                title=title,
                duration=check[0]["dur"],
            )
            button = stream_markup(_, chat_id)
            run = await app.send_photo(
                chat_id=original_chat_id,
                photo=img,
                caption=_["stream_1"].format(
                    f"https://t.me/{app.username}?start=info_{videoid}",
                    title[:23],
                    check[0]["dur"],
                    user,
                ),
                reply_markup=InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
        elif "vid_" in queued:
            mystic = await app.send_message(original_chat_id, _["call_7"])
            try:
                file_path, _direct = await YouTube.download(
                    videoid,
                    mystic,
                    videoid=True,
                    video=video,
                )
            except Exception:
                return await mystic.edit_text(
                    _["call_6"], disable_web_page_preview=True
                )
            try:
                await self._play_on_assistant(client, chat_id, file_path, video=video)
            except Exception:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            img = await get_thumb(
                videoid,
                title=title,
                duration=check[0]["dur"],
            )
            button = stream_markup(_, chat_id)
            await mystic.delete()
            run = await app.send_photo(
                chat_id=original_chat_id,
                photo=img,
                caption=_["stream_1"].format(
                    f"https://t.me/{app.username}?start=info_{videoid}",
                    title[:23],
                    check[0]["dur"],
                    user,
                ),
                reply_markup=InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "stream"

        elif "index_" in queued:
            try:
                await self._play_on_assistant(client, chat_id, videoid, video=video)
            except Exception:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            button = stream_markup(_, chat_id)
            run = await app.send_photo(
                chat_id=original_chat_id,
                photo=config.STREAM_IMG_URL,
                caption=_["stream_2"].format(user),
                reply_markup=InlineKeyboardMarkup(button),
            )
            db[chat_id][0]["mystic"] = run
            db[chat_id][0]["markup"] = "tg"
        else:
            try:
                await self._play_on_assistant(client, chat_id, queued, video=video)
            except Exception:
                return await app.send_message(
                    original_chat_id,
                    text=_["call_6"],
                )
            if videoid == "telegram":
                button = stream_markup(_, chat_id)
                run = await app.send_photo(
                    chat_id=original_chat_id,
                    photo=(
                        config.TELEGRAM_AUDIO_URL
                        if str(streamtype) == "audio"
                        else config.TELEGRAM_VIDEO_URL
                    ),
                    caption=_["stream_1"].format(
                        config.SUPPORT_CHAT, title[:23], check[0]["dur"], user
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
            elif videoid == "soundcloud":
                button = stream_markup(_, chat_id)
                run = await app.send_photo(
                    chat_id=original_chat_id,
                    photo=config.SOUNCLOUD_IMG_URL,
                    caption=_["stream_1"].format(
                        config.SUPPORT_CHAT, title[:23], check[0]["dur"], user
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "tg"
            else:
                img = await get_thumb(
                    videoid,
                    title=title,
                    duration=check[0]["dur"],
                )
                button = stream_markup(_, chat_id)
                run = await app.send_photo(
                    chat_id=original_chat_id,
                    photo=img,
                    caption=_["stream_1"].format(
                        f"https://t.me/{app.username}?start=info_{videoid}",
                        title[:23],
                        check[0]["dur"],
                        user,
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                db[chat_id][0]["mystic"] = run
                db[chat_id][0]["markup"] = "stream"

    @capture_internal_err
    async def ping(self):
        active_clients = [
            client
            for string, client in [
                (config.STRING1, self.one),
                (config.STRING2, self.two),
                (config.STRING3, self.three),
                (config.STRING4, self.four),
                (config.STRING5, self.five),
            ]
            if string and client.is_started
        ]
        return "0" if not active_clients else "0.0"

    @capture_internal_err
    async def start(self):
        LOGGER(__name__).info("Starting RTgCalls Client...\n")
        if config.STRING1:
            await self.one.start()
        if config.STRING2:
            await self.two.start()
        if config.STRING3:
            await self.three.start()
        if config.STRING4:
            await self.four.start()
        if config.STRING5:
            await self.five.start()

    @capture_internal_err
    async def decorators(self):
        for string, client in [
            (config.STRING1, self.one),
            (config.STRING2, self.two),
            (config.STRING3, self.three),
            (config.STRING4, self.four),
            (config.STRING5, self.five),
        ]:
            if not string:
                continue

            @client.on_playback_ended
            async def _on_playback_ended(rtg_client: RTgCalls, chat_id: int):
                await self.change_stream(rtg_client, chat_id)

            @client.on_call_left
            async def _on_call_left(_rtg_client: RTgCalls, chat_id: int):
                if db.get(chat_id):
                    await self.stop_stream(chat_id)

            @client.on_transport_disconnected
            async def _on_transport_disconnected(_rtg_client: RTgCalls, chat_id: int):
                if db.get(chat_id):
                    await self.stop_stream(chat_id)

            @client.on_fatal_error
            async def _on_fatal_error(_rtg_client: RTgCalls, chat_id: int, _exc: Exception):
                if db.get(chat_id):
                    await self.stop_stream(chat_id)


Alone = Call()
