"""
Telegram webhook for Vercel.
All conversation state is stored in TelegramBotState (database), not process RAM.
"""
import json
import logging
from decimal import Decimal, InvalidOperation

import telebot
from telebot.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton,
)
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import close_old_connections
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import (
    Product, ProductImage, Category, Banner, CustomerInterest,
    TelegramBotState,
)

logger = logging.getLogger(__name__)
_bot = None
_handlers_ready = False


def get_bot():
    global _bot, _handlers_ready
    if not settings.TELEGRAM_BOT_TOKEN:
        return None
    if _bot is None:
        _bot = telebot.TeleBot(settings.TELEGRAM_BOT_TOKEN, threaded=False)
    if not _handlers_ready:
        register_handlers(_bot)
        _handlers_ready = True
    return _bot


def state_get(chat_id):
    row, _ = TelegramBotState.objects.get_or_create(chat_id=chat_id)
    return row


def state_set(chat_id, state="", data=None):
    row, _ = TelegramBotState.objects.get_or_create(chat_id=chat_id)
    row.state = state
    row.data = data or {}
    row.save(update_fields=["state", "data", "updated_at"])
    return row


def state_clear(chat_id):
    TelegramBotState.objects.filter(chat_id=chat_id).delete()


def is_admin(user_id):
    return bool(settings.TELEGRAM_ADMIN_ID) and user_id == settings.TELEGRAM_ADMIN_ID


def main_menu():
    kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        KeyboardButton("➕ បញ្ចូលទំនិញថ្មី"),
        KeyboardButton("📦 ទំនិញទាំងអស់"),
        KeyboardButton("👀 ភ្ញៀវចាប់អារម្មណ៍"),
        KeyboardButton("🏷️ បង្កើតប្រភេទទំនិញ"),
        KeyboardButton("🖼️ ប្តូរ Banner"),
        KeyboardButton("❌ បោះបង់"),
    )
    return kb


def register_handlers(bot):
    # ---------- shared helpers ----------
    def send_product_card(chat_id, product):
        cat = product.category.name if product.category else "គ្មានប្រភេទ"
        caption = (
            f"📦 *{product.name}*\n━━━━━━━━━━━━━━━━━━━━\n"
            f"💵 តម្លៃ៖ *${product.price}*\n"
            f"📌 ស្ថានភាព៖ *{product.get_status_display()}*\n"
            f"🏷️ ប្រភេទ៖ {cat}\n"
            f"🖼️ រូបភាព៖ {product.images.count() + 1} សន្លឹក\n"
            f"📝 ពិពណ៌នា៖ {product.description or 'គ្មាន'}"
        )
        kb = InlineKeyboardMarkup(row_width=2)
        kb.add(
            InlineKeyboardButton("✏️ កែឈ្មោះ", callback_data=f"editname_{product.pk}"),
            InlineKeyboardButton("💲 កែតម្លៃ", callback_data=f"editprice_{product.pk}"),
            InlineKeyboardButton("🔄 ប្តូរស្តុក/Pre-Order", callback_data=f"togglestatus_{product.pk}"),
            InlineKeyboardButton("🗑️ លុបទំនិញនេះ", callback_data=f"delconfirm_{product.pk}"),
        )
        kb.add(InlineKeyboardButton("🔙 ត្រឡប់ទៅបញ្ជីទំនិញ", callback_data="plist_0"))
        try:
            # Telegram can fetch the public HTTPS image URL directly. This avoids
            # relying on a local /var/task/media path on Vercel.
            bot.send_photo(
                chat_id, product.image.url, caption=caption,
                reply_markup=kb, parse_mode="Markdown"
            )
        except Exception:
            logger.exception("Could not send product image to Telegram")
            bot.send_message(chat_id, caption, reply_markup=kb, parse_mode="Markdown")

    def product_page(page=0):
        per_page = 6
        qs = Product.objects.all().order_by("-created_at")
        total = qs.count()
        items = qs[page * per_page:(page + 1) * per_page]
        kb = InlineKeyboardMarkup(row_width=1)
        for item in items:
            icon = "✅" if item.status == "in_stock" else "⏳"
            kb.add(InlineKeyboardButton(
                f"{icon} {item.name} — ${item.price}",
                callback_data=f"manage_{item.pk}"
            ))
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ មុន", callback_data=f"plist_{page-1}"))
        if (page + 1) * per_page < total:
            nav.append(InlineKeyboardButton("បន្ទាប់ ➡️", callback_data=f"plist_{page+1}"))
        if nav:
            kb.row(*nav)
        return f"📦 *បញ្ជីទំនិញទាំងអស់ (សរុប {total} មុខ)*\n👇 ជ្រើសរើសទំនិញ៖", kb

    def banner_dashboard(chat_id):
        banners = list(Banner.objects.filter(is_active=True).order_by("id"))
        kb = InlineKeyboardMarkup(row_width=2)
        if len(banners) < 3:
            kb.add(InlineKeyboardButton(
                f"➕ បន្ថែម Banner ថ្មី ({len(banners)}/3)", callback_data="banner_add"
            ))
        for i, banner in enumerate(banners, 1):
            kb.row(
                InlineKeyboardButton(f"🔄 ប្តូររូបទី {i}", callback_data=f"banner_rep_{banner.pk}_{i}"),
                InlineKeyboardButton(f"🗑️ លុបទី {i}", callback_data=f"banner_del_{banner.pk}"),
            )
        if len(banners) >= 2:
            kb.add(InlineKeyboardButton(
                f"💥 លុប Banner ទាំង {len(banners)} រូប", callback_data="banner_del_all_confirm"
            ))
        bot.send_message(
            chat_id,
            f"🖼️ *ការគ្រប់គ្រង Banner (បច្ចុប្បន្នមាន {len(banners)}/3 រូប)*\n"
            "• ប្តូររូប ឬលុបម្តងមួយ\n• អាចមាន Banner អតិបរមា ៣ រូប",
            reply_markup=kb, parse_mode="Markdown"
        )

    def begin_product(chat_id):
        cats = Category.objects.all().order_by("name")
        state_set(chat_id, "add_category", {"photos": []})
        if cats.exists():
            kb = InlineKeyboardMarkup(row_width=2)
            for cat in cats:
                kb.add(InlineKeyboardButton(cat.name, callback_data=f"cat_{cat.pk}"))
            kb.add(InlineKeyboardButton("⏭️ មិនរើសប្រភេទ (Skip)", callback_data="cat_none"))
            bot.send_message(chat_id, "១️⃣ សូមជ្រើសរើស *ប្រភេទទំនិញ*៖", reply_markup=kb, parse_mode="Markdown")
        else:
            state_set(chat_id, "add_name", {"photos": [], "category_id": None})
            bot.send_message(chat_id, "១️⃣ សូមបញ្ចូល *ឈ្មោះទំនិញ*៖", parse_mode="Markdown")

    def finish_product(chat_id, data):
        photos = data.get("photos", [])[:8]
        if not photos:
            bot.send_message(chat_id, "⚠️ សូមផ្ញើរូបភាពយ៉ាងតិច ១ សន្លឹក។")
            return
        product = Product(
            category_id=data.get("category_id"),
            name=data["name"],
            price=Decimal(str(data["price"])),
            status=data.get("status", "in_stock"),
            description=data.get("description", ""),
        )
        first = bot.get_file(photos[0])
        product.image.save(
            f"product_{chat_id}_{first.file_unique_id}.jpg",
            ContentFile(bot.download_file(first.file_path)),
            save=True,
        )
        for file_id in photos[1:]:
            info = bot.get_file(file_id)
            image = ProductImage(product=product)
            image.image.save(
                f"product_{chat_id}_{info.file_unique_id}.jpg",
                ContentFile(bot.download_file(info.file_path)),
                save=True,
            )
        state_clear(chat_id)
        bot.send_message(
            chat_id,
            f"✅ បានបញ្ចូលទំនិញ *{product.name}* ({len(photos)} រូប) ជោគជ័យ!",
            parse_mode="Markdown", reply_markup=main_menu()
        )

    # ---------- message handlers ----------
    @bot.message_handler(commands=["start", "menu", "help"])
    def welcome(message):
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "សួស្តី! នេះជាប្រព័ន្ធគ្រប់គ្រងហាង។")
            return
        state_clear(message.chat.id)
        bot.send_message(
            message.chat.id,
            "🏪 *ផ្ទាំងគ្រប់គ្រងហាង (ADMIN DASHBOARD)*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 ទំនិញសរុប៖ *{Product.objects.count()}* មុខ\n"
            f"👀 ភ្ញៀវចាប់អារម្មណ៍៖ *{CustomerInterest.objects.count()}* ដង\n"
            "👇 សូមជ្រើសរើសមុខងារខាងក្រោម៖",
            reply_markup=main_menu(), parse_mode="Markdown"
        )

    @bot.message_handler(func=lambda m: m.text in ["❌ បោះបង់", "/cancel"])
    def cancel(message):
        if not is_admin(message.from_user.id):
            return
        state_clear(message.chat.id)
        bot.send_message(message.chat.id, "❌ បានបោះបង់។", reply_markup=main_menu())

    @bot.message_handler(func=lambda m: m.text in ["➕ បញ្ចូលទំនិញថ្មី", "/add"])
    def add_product(message):
        if is_admin(message.from_user.id):
            begin_product(message.chat.id)

    @bot.message_handler(func=lambda m: m.text in ["📦 ទំនិញទាំងអស់", "/products"])
    def all_products(message):
        if not is_admin(message.from_user.id):
            return
        if not Product.objects.exists():
            bot.send_message(message.chat.id, "📭 មិនទាន់មានទំនិញក្នុងហាងទេ។", reply_markup=main_menu())
            return
        text, kb = product_page(0)
        bot.send_message(message.chat.id, text, reply_markup=kb, parse_mode="Markdown")

    @bot.message_handler(func=lambda m: m.text in ["👀 ភ្ញៀវចាប់អារម្មណ៍", "/leads"])
    def leads(message):
        if not is_admin(message.from_user.id):
            return
        qs = CustomerInterest.objects.all().order_by("-created_at")[:15]
        if not qs:
            bot.send_message(message.chat.id, "📭 មិនទាន់មានភ្ញៀវចាប់អារម្មណ៍ទេ។", reply_markup=main_menu())
            return
        lines = ["👀 *ប្រវត្តិភ្ញៀវចាប់អារម្មណ៍ (១៥ ចុងក្រោយ)*"]
        for i, item in enumerate(qs, 1):
            lines.append(f"*{i}. {item.product_name}* — ${item.price} | {item.status_label}")
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("🗑️ លុបប្រវត្តិទាំងអស់", callback_data="clear_interests"))
        bot.send_message(message.chat.id, "\n".join(lines), reply_markup=kb, parse_mode="Markdown")

    @bot.message_handler(func=lambda m: m.text in ["🏷️ បង្កើតប្រភេទទំនិញ", "/addcat"])
    def add_category(message):
        if is_admin(message.from_user.id):
            state_set(message.chat.id, "category_name", {})
            bot.send_message(message.chat.id, "🏷️ សូមបញ្ចូលឈ្មោះប្រភេទទំនិញ៖")

    @bot.message_handler(func=lambda m: m.text in ["🖼️ ប្តូរ Banner", "/banner"])
    def banners(message):
        if is_admin(message.from_user.id):
            banner_dashboard(message.chat.id)

    @bot.message_handler(content_types=["photo"])
    def photo_message(message):
        if not is_admin(message.from_user.id):
            return
        row = state_get(message.chat.id)
        data = row.data or {}
        if row.state == "add_photos":
            photos = data.setdefault("photos", [])
            if len(photos) >= 8:
                bot.send_message(message.chat.id, "⚠️ អាចដាក់បានត្រឹម ៨ រូប។")
                return
            photos.append(message.photo[-1].file_id)
            state_set(message.chat.id, "add_photos", data)
            kb = InlineKeyboardMarkup()
            kb.add(InlineKeyboardButton(
                f"✅ រួចរាល់ (រក្សាទុក {len(photos)} រូប)", callback_data="save_photos_done"
            ))
            bot.reply_to(message, f"📸 បានទទួលរូបទី {len(photos)}/8។ ផ្ញើបន្ថែម ឬចុចរួចរាល់។", reply_markup=kb)
        elif row.state == "banner_photo":
            try:
                file_info = bot.get_file(message.photo[-1].file_id)
                content = ContentFile(bot.download_file(file_info.file_path))
                replace_pk = data.get("replace_pk")
                if replace_pk:
                    banner = Banner.objects.filter(pk=replace_pk).first()
                    if not banner:
                        bot.send_message(message.chat.id, "រក Banner មិនឃើញទេ។")
                    else:
                        banner.image.save(f"banner_{banner.pk}.jpg", content, save=True)
                        bot.send_message(message.chat.id, "✅ បានប្តូរ Banner រួចរាល់។", reply_markup=main_menu())
                elif Banner.objects.filter(is_active=True).count() >= 3:
                    bot.send_message(message.chat.id, "⚠️ មាន Banner គ្រប់ ៣ រូបហើយ។")
                else:
                    banner = Banner()
                    banner.image.save(f"banner_{message.chat.id}_{file_info.file_unique_id}.jpg", content, save=True)
                    bot.send_message(message.chat.id, "✅ បានបន្ថែម Banner រួចរាល់។", reply_markup=main_menu())
                state_clear(message.chat.id)
                banner_dashboard(message.chat.id)
            except Exception:
                logger.exception("Banner upload failed")
                bot.send_message(message.chat.id, "⚠️ រក្សាទុក Banner មិនបានទេ។ សូមពិនិត្យ File Storage។")

    @bot.message_handler(content_types=["text"])
    def text_message(message):
        if not is_admin(message.from_user.id):
            return
        chat_id = message.chat.id
        row = state_get(chat_id)
        data = row.data or {}
        value = (message.text or "").strip()
        if row.state == "add_name":
            if not value:
                bot.send_message(chat_id, "សូមបញ្ចូលឈ្មោះទំនិញ។")
                return
            data["name"] = value
            state_set(chat_id, "add_price", data)
            bot.send_message(chat_id, "២️⃣ សូមបញ្ចូលតម្លៃទំនិញ (ឧ. 15.50)៖")
        elif row.state == "add_price":
            try:
                price = Decimal(value)
                if price <= 0:
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                bot.send_message(chat_id, "⚠️ តម្លៃមិនត្រឹមត្រូវ។ សូមបញ្ចូលជាលេខវិជ្ជមាន៖")
                return
            data["price"] = str(price)
            state_set(chat_id, "add_status", data)
            kb = InlineKeyboardMarkup()
            kb.row(
                InlineKeyboardButton("✅ មានក្នុងស្តុក", callback_data="status_in_stock"),
                InlineKeyboardButton("⏳ Pre-Order", callback_data="status_pre_order"),
            )
            bot.send_message(chat_id, "៣️⃣ សូមជ្រើសរើសស្ថានភាព៖", reply_markup=kb)
        elif row.state == "add_description":
            data["description"] = "" if value.lower() == "skip" else value
            state_set(chat_id, "add_photos", data)
            bot.send_message(chat_id, "៥️⃣ សូមផ្ញើរូបភាព ១–៨ សន្លឹក ហើយចុចប៊ូតុងរួចរាល់។")
        elif row.state == "category_name":
            cat, _ = Category.objects.get_or_create(name=value)
            state_clear(chat_id)
            bot.send_message(chat_id, f"✅ បានបង្កើតប្រភេទ *{cat.name}* រួចរាល់។", parse_mode="Markdown", reply_markup=main_menu())
        elif row.state == "edit_name":
            product = Product.objects.filter(pk=data.get("product_id")).first()
            if product:
                product.name = value
                product.save()
                bot.send_message(chat_id, "✅ បានកែឈ្មោះទំនិញរួចរាល់។")
                send_product_card(chat_id, product)
            state_clear(chat_id)
        elif row.state == "edit_price":
            try:
                price = Decimal(value)
                if price <= 0:
                    raise InvalidOperation
                product = Product.objects.filter(pk=data.get("product_id")).first()
                if product:
                    product.price = price
                    product.save()
                    bot.send_message(chat_id, "✅ បានកែតម្លៃទំនិញរួចរាល់។")
                    send_product_card(chat_id, product)
                state_clear(chat_id)
            except (InvalidOperation, ValueError):
                bot.send_message(chat_id, "⚠️ តម្លៃមិនត្រឹមត្រូវ។ សូមបញ្ចូលម្ដងទៀត៖")
        elif row.state == "banner_photo":
            bot.send_message(chat_id, "⚠️ សូមផ្ញើជារូបភាព មិនមែនអក្សរទេ។")

    # ---------- callback handlers ----------
    @bot.callback_query_handler(func=lambda c: True)
    def callbacks(call):
        if not is_admin(call.from_user.id):
            bot.answer_callback_query(call.id, "មិនមានសិទ្ធិប្រើប្រាស់ទេ។")
            return
        chat_id, data = call.message.chat.id, call.data
        try:
            if data == "clear_interests":
                CustomerInterest.objects.all().delete()
                bot.answer_callback_query(call.id, "បានលុបប្រវត្តិរួចរាល់")
                bot.edit_message_text("🗑️ បានសម្អាតប្រវត្តិភ្ញៀវចាប់អារម្មណ៍។", chat_id, call.message.message_id)
            elif data.startswith("plist_"):
                text, kb = product_page(max(0, int(data.split("_")[1])))
                bot.answer_callback_query(call.id)
                bot.edit_message_text(text, chat_id, call.message.message_id, reply_markup=kb, parse_mode="Markdown")
            elif data.startswith("manage_"):
                product = Product.objects.filter(pk=int(data.split("_")[1])).first()
                bot.answer_callback_query(call.id)
                if product:
                    try: bot.delete_message(chat_id, call.message.message_id)
                    except Exception: pass
                    send_product_card(chat_id, product)
            elif data.startswith("togglestatus_"):
                product = Product.objects.filter(pk=int(data.split("_")[1])).first()
                if product:
                    product.status = "pre_order" if product.status == "in_stock" else "in_stock"
                    product.save()
                    bot.answer_callback_query(call.id, product.get_status_display())
                    try: bot.delete_message(chat_id, call.message.message_id)
                    except Exception: pass
                    send_product_card(chat_id, product)
            elif data.startswith("editname_") or data.startswith("editprice_"):
                pk = int(data.split("_")[1])
                field = "edit_name" if data.startswith("editname_") else "edit_price"
                state_set(chat_id, field, {"product_id": pk})
                bot.answer_callback_query(call.id)
                bot.send_message(chat_id, "✏️ សូមបញ្ចូលឈ្មោះថ្មី៖" if field == "edit_name" else "💲 សូមបញ្ចូលតម្លៃថ្មី៖")
            elif data.startswith("delconfirm_"):
                pk = int(data.split("_")[1])
                kb = InlineKeyboardMarkup()
                kb.row(
                    InlineKeyboardButton("✅ បាទ/ចាស លុប", callback_data=f"deldo_{pk}"),
                    InlineKeyboardButton("❌ រក្សាទុក", callback_data=f"manage_{pk}"),
                )
                bot.answer_callback_query(call.id)
                bot.edit_message_caption("⚠️ *តើអ្នកពិតជាចង់លុបទំនិញនេះមែនទេ?*", chat_id, call.message.message_id, reply_markup=kb, parse_mode="Markdown")
            elif data.startswith("deldo_"):
                product = Product.objects.filter(pk=int(data.split("_")[1])).first()
                if product:
                    name = product.name
                    product.delete()
                    bot.answer_callback_query(call.id, "បានលុបរួចរាល់")
                    try: bot.delete_message(chat_id, call.message.message_id)
                    except Exception: pass
                    bot.send_message(chat_id, f"🗑️ បានលុបទំនិញ {name} រួចរាល់។", reply_markup=main_menu())
            elif data.startswith("cat_"):
                raw = data.split("_", 1)[1]
                state = state_get(chat_id)
                d = state.data or {"photos": []}
                if state.state != "add_category":
                    bot.answer_callback_query(call.id, "សំណើនេះផុតកំណត់ហើយ។")
                    return
                d["category_id"] = None if raw == "none" else int(raw)
                state_set(chat_id, "add_name", d)
                bot.answer_callback_query(call.id)
                bot.edit_message_text("បានជ្រើសរើសប្រភេទរួចរាល់។", chat_id, call.message.message_id)
                bot.send_message(chat_id, "១️⃣ សូមបញ្ចូលឈ្មោះទំនិញ៖")
            elif data.startswith("status_"):
                state = state_get(chat_id)
                d = state.data or {}
                if state.state != "add_status":
                    bot.answer_callback_query(call.id, "សំណើនេះផុតកំណត់ហើយ។")
                    return
                d["status"] = "in_stock" if data == "status_in_stock" else "pre_order"
                state_set(chat_id, "add_description", d)
                bot.answer_callback_query(call.id)
                bot.edit_message_text("បានជ្រើសរើសស្ថានភាពរួចរាល់។", chat_id, call.message.message_id)
                bot.send_message(chat_id, "៤️⃣ សូមបញ្ចូលការពិពណ៌នា ឬវាយ `skip` ដើម្បីរំលង៖", parse_mode="Markdown")
            elif data == "save_photos_done":
                row = state_get(chat_id)
                if row.state != "add_photos":
                    bot.answer_callback_query(call.id, "គ្មានដំណើរការបញ្ចូលរូបភាពទេ។")
                    return
                bot.answer_callback_query(call.id)
                finish_product(chat_id, row.data or {})
                try: bot.edit_message_text("✅ បានរក្សាទុកទំនិញរួចរាល់។", chat_id, call.message.message_id)
                except Exception: pass
            elif data == "banner_add":
                if Banner.objects.filter(is_active=True).count() >= 3:
                    bot.answer_callback_query(call.id, "មាន Banner គ្រប់ ៣ រូបហើយ។")
                    return
                state_set(chat_id, "banner_photo", {})
                bot.answer_callback_query(call.id)
                bot.send_message(chat_id, "📸 សូមផ្ញើរូបភាព Banner ថ្មី៖")
            elif data.startswith("banner_rep_"):
                parts = data.split("_")
                state_set(chat_id, "banner_photo", {"replace_pk": int(parts[2])})
                bot.answer_callback_query(call.id)
                bot.send_message(chat_id, f"🔄 សូមផ្ញើរូបភាពថ្មីសម្រាប់ Banner ទី {parts[3]}៖")
            elif data.startswith("banner_del_") and not data.startswith("banner_del_all"):
                Banner.objects.filter(pk=int(data.split("_")[2])).delete()
                bot.answer_callback_query(call.id, "បានលុប Banner រួចរាល់")
                try: bot.delete_message(chat_id, call.message.message_id)
                except Exception: pass
                banner_dashboard(chat_id)
            elif data == "banner_del_all_confirm":
                kb = InlineKeyboardMarkup()
                kb.row(
                    InlineKeyboardButton("✅ លុបទាំងអស់", callback_data="banner_del_all_do"),
                    InlineKeyboardButton("❌ រក្សាទុក", callback_data="banner_back"),
                )
                bot.answer_callback_query(call.id)
                bot.edit_message_text("⚠️ តើអ្នកពិតជាចង់លុប Banner ទាំងអស់មែនទេ?", chat_id, call.message.message_id, reply_markup=kb)
            elif data == "banner_del_all_do":
                Banner.objects.filter(is_active=True).delete()
                bot.answer_callback_query(call.id, "បានលុបទាំងអស់")
                try: bot.delete_message(chat_id, call.message.message_id)
                except Exception: pass
                banner_dashboard(chat_id)
            elif data == "banner_back":
                bot.answer_callback_query(call.id)
                try: bot.delete_message(chat_id, call.message.message_id)
                except Exception: pass
                banner_dashboard(chat_id)
            else:
                bot.answer_callback_query(call.id)
        except Exception:
            logger.exception("Telegram callback failed: %s", data)
            try: bot.answer_callback_query(call.id, "មានបញ្ហា សូមព្យាយាមម្ដងទៀត។")
            except Exception: pass


@csrf_exempt
@require_POST
def telegram_webhook(request):
    if not settings.TELEGRAM_BOT_TOKEN:
        return HttpResponse("Telegram bot token is not configured.", status=503)
    secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
    if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
        return HttpResponseForbidden("Forbidden")
    try:
        update_data = json.loads(request.body.decode("utf-8"))
        close_old_connections()
        bot = get_bot()
        bot.process_new_updates([telebot.types.Update.de_json(update_data)])
        return HttpResponse("OK")
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("Invalid update")
    except Exception:
        logger.exception("Telegram webhook processing failed")
        return HttpResponse("Webhook error", status=500)
