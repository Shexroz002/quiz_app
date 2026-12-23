import asyncio
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError

from app.bot.handlers.challenge import router as challenge_router
from app.bot.handlers.channel import router as channel_router
from app.bot.handlers.menu import router as menu_router
from app.bot.handlers.quiz import router as quiz_router
from app.bot.handlers.quiz_room import router as quiz_room_router
from app.bot.handlers.start import router as start_router
from app.core.config import settings


def build_dispatcher() -> Dispatcher:
    """Router daraxti.

    Alohida funksiya, chunki marshrutni test ham shu yerdan quradi: nusxa
    ko'chirilgan ulanish `main()` o'zgarganda jim qolib, "tugma bosilganda
    hech narsa bo'lmaydi" xatosini o'tkazib yuborardi.
    """
    dp = Dispatcher()

    private_router = Router(name="private")
    private_router.message.filter(F.chat.type == ChatType.PRIVATE)
    private_router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    private_router.include_routers(
        start_router,
        menu_router,
        quiz_router,
        channel_router,
    )

    # Guruh va kanal hodisalari challenge/quiz_room routerlariga boradi: ular
    # chat turini o'z filtrlarida tekshiradi, shuning uchun shu yerda alohida
    # "group" routeri kerak emas.
    dp.include_routers(
        private_router,
        challenge_router,
        quiz_room_router,
    )
    return dp


async def _verify_token(bot: Bot):
    """`get_me()`, tarmoq uzilishida qayta urinish bilan.

    Faqat `Unauthorized` doimiy xato. Qolgani -- DNS, TLS, provayder ulanishni
    uzishi -- vaqtinchalik, va ular uchun to'xtash xato bo'lardi: konteyner
    `restart: always` bilan qayta ishga tushish halqasiga tushib qolardi,
    ya'ni tarmoq tiklanganda ham bot o'zini tiklay olmasdi. `start_polling`
    ham aynan shunday qayta urinadi, shuning uchun bu tekshiruv ham shunday
    qiladi -- u faqat tokenni tekshiradi, tarmoqni emas.
    """
    delay = 2.0
    while True:
        try:
            return await bot.get_me()
        except TelegramNetworkError as exc:
            logging.warning(
                "Telegram'ga ulanib bo'lmadi (%s). %.0f s dan keyin qayta urinaman.",
                exc,
                delay,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)


async def main():
    # Without this the bot prints nothing at all -- not even which account it
    # polls as -- which makes "it does not answer in that chat" undebuggable.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)

    # Tokenni polling boshlanishidan oldin tekshiramiz.
    #
    # `Unauthorized` -- doimiy xato: token BotFather'da bekor qilingan yoki
    # noto'g'ri ko'chirilgan. Lekin `start_polling` uni tarmoq uzilishi kabi
    # qayta urinaveradi, har 5 soniyada. Bir marta bot shu holatda 12 soat
    # "ishlayotgandek" turib, hech kimga javob bermagan edi -- loglar to'lib
    # ketgan, konteyner esa "sog'lom" ko'ringan.
    #
    # Shuning uchun bu yerda to'xtaymiz: jarayon chiqadi, qayta ishga tushirish
    # siyosati va monitoring xatoni darrov ko'rsatadi.
    try:
        me = await _verify_token(bot)
    except TelegramUnauthorizedError:
        logging.critical(
            "TELEGRAM_BOT_TOKEN qabul qilinmadi (Unauthorized). "
            "Tokenni @BotFather -> /mybots -> API Token orqali yangilang."
        )
        await bot.session.close()
        raise SystemExit(1)

    logging.info("Bot ishga tushdi: @%s (id=%s)", me.username, me.id)
    await build_dispatcher().start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
