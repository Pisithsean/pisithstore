import telebot
from telebot.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from django.conf import settings
from django.utils import timezone
from django.core.management.base import BaseCommand
from django.core.files.base import ContentFile
from store.models import Product, ProductImage, Category, Banner, CustomerInterest

user_data = {}

class Command(BaseCommand):
    help = 'Run Telegram Bot with Admin Dashboard UI'

    def handle(self, *args, **kwargs):
        bot = telebot.TeleBot(settings.TELEGRAM_BOT_TOKEN)
        admin_id = settings.TELEGRAM_ADMIN_ID

        self.stdout.write(self.style.SUCCESS('✅ Telegram Bot Dashboard កំពុងដំណើរការ...'))

        def is_admin(user_id):
            return user_id == admin_id

        # Menu ប៊ូតុងធំៗខាងក្រោមប្រអប់ឆាត (Persistent Admin Menu)
        def get_main_menu():
            markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            markup.add(
                KeyboardButton("➕ បញ្ចូលទំនិញថ្មី"),
                KeyboardButton("📦 ទំនិញទាំងអស់"),
                KeyboardButton("👀 ភ្ញៀវចាប់អារម្មណ៍"),
                KeyboardButton("🏷️ បង្កើតប្រភេទទំនិញ"),
                KeyboardButton("🖼️ ប្តូរ Banner"),
                KeyboardButton("❌ បោះបង់")
            )
            return markup

        @bot.message_handler(commands=['start', 'menu', 'help'])
        def send_welcome(message):
            if not is_admin(message.from_user.id):
                bot.reply_to(message, "សួស្តី! នេះជាប្រព័ន្ធគ្រប់គ្រងហាង។")
                return
            user_data.pop(message.chat.id, None)
            total_products = Product.objects.count()
            total_interests = CustomerInterest.objects.count()
            text = (
                "🏪 *ផ្ទាំងគ្រប់គ្រងហាង (ADMIN DASHBOARD)*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"📦 ទំនិញសរុប៖ *{total_products}* មុខ\n"
                f"👀 ភ្ញៀវចុចមើល/ចាប់អារម្មណ៍៖ *{total_interests}* ដង\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "👇 សូមជ្រើសរើសមុខងារខាងក្រោម៖"
            )
            bot.send_message(message.chat.id, text, reply_markup=get_main_menu(), parse_mode='Markdown')

        @bot.message_handler(func=lambda m: m.text in ["❌ បោះបង់", "/cancel"])
        def cancel_action(message):
            if not is_admin(message.from_user.id):
                return
            user_data.pop(message.chat.id, None)
            bot.send_message(message.chat.id, "❌ បានបោះបង់ប្រតិបត្តិការ និងត្រឡប់មក Menu ដើម។", reply_markup=get_main_menu())

        # =====================================================================
        # ១. មុខងារមើលការចាប់អារម្មណ៍របស់ភ្ញៀវ (Customer Interests)
        # =====================================================================
        @bot.message_handler(func=lambda m: m.text in ["👀 ភ្ញៀវចាប់អារម្មណ៍", "/leads"])
        def view_customer_interests(message):
            if not is_admin(message.from_user.id):
                return
            interests = CustomerInterest.objects.all().order_by('-created_at')[:15]
            if not interests:
                bot.send_message(message.chat.id, "📭 មិនទាន់មានភ្ញៀវចុចប៊ូតុងទិញទំនិញនៅឡើយទេ។", reply_markup=get_main_menu())
                return

            lines = ["👀 *ប្រវត្តិភ្ញៀវចាប់អារម្មណ៍ទិញ (១៥ នាក់ចុងក្រោយ)*\n━━━━━━━━━━━━━━━━━━━━"]
            for idx, item in enumerate(interests, start=1):
                local_dt = timezone.localtime(item.created_at).strftime("%d/%m %H:%M")
                lines.append(
                    f"*{idx}. {item.product_name}*\n"
                    f"   💵 ${item.price} | 📌 {item.status_label} | 🕒 `{local_dt}`"
                )
            
            markup = InlineKeyboardMarkup()
            markup.add(InlineKeyboardButton("🗑️ លុបប្រវត្តិទាំងអស់", callback_data="clear_interests"))
            bot.send_message(message.chat.id, "\n".join(lines), reply_markup=markup, parse_mode='Markdown')

        @bot.callback_query_handler(func=lambda call: call.data == 'clear_interests')
        def clear_interests_callback(call):
            if not is_admin(call.from_user.id):
                return
            CustomerInterest.objects.all().delete()
            bot.answer_callback_query(call.id, "បានលុបប្រវត្តិរួចរាល់!")
            bot.edit_message_text("🗑️ បានសម្អាតប្រវត្តិភ្ញៀវចាប់អារម្មណ៍ទាំងអស់រួចរាល់។", call.message.chat.id, call.message.message_id)

        # =====================================================================
        # ២. មុខងារមើលទំនិញទាំងអស់ + កែប្រែ + លុប (Manage Products)
        # =====================================================================
        def build_product_list_page(page=0):
            per_page = 6
            products = Product.objects.all().order_by('-created_at')
            total = products.count()
            start = page * per_page
            end = start + per_page
            items = products[start:end]

            markup = InlineKeyboardMarkup(row_width=1)
            for p in items:
                status_icon = "✅" if p.status == 'in_stock' else "⏳"
                markup.add(InlineKeyboardButton(f"{status_icon} {p.name} — ${p.price}", callback_data=f"manage_{p.pk}"))

            nav_btns = []
            if page > 0:
                nav_btns.append(InlineKeyboardButton("⬅️ មុន", callback_data=f"plist_{page-1}"))
            if end < total:
                nav_btns.append(InlineKeyboardButton("បន្ទាប់ ➡️", callback_data=f"plist_{page+1}"))
            if nav_btns:
                markup.row(*nav_btns)

            text = f"📦 *បញ្ជីទំនិញទាំងអស់ (សរុប {total} មុខ)*\n👇 ចុចលើទំនិញណាមួយដើម្បី កែប្រែ ឬ លុប៖"
            return text, markup

        @bot.message_handler(func=lambda m: m.text in ["📦 ទំនិញទាំងអស់", "/products"])
        def list_all_products(message):
            if not is_admin(message.from_user.id):
                return
            if Product.objects.count() == 0:
                bot.send_message(message.chat.id, "📭 មិនទាន់មានទំនិញក្នុងហាងទេ។ ចុច **➕ បញ្ចូលទំនិញថ្មី** ដើម្បីបន្ថែម!", parse_mode='Markdown')
                return
            text, markup = build_product_list_page(0)
            bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode='Markdown')

        @bot.callback_query_handler(func=lambda call: call.data.startswith('plist_'))
        def paginate_products(call):
            if not is_admin(call.from_user.id):
                return
            page = int(call.data.split('_')[1])
            text, markup = build_product_list_page(page)
            bot.answer_callback_query(call.id)
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

        def send_product_manage_card(chat_id, product):
            cat_name = product.category.name if product.category else "គ្មានប្រភេទ"
            extra_count = product.images.count() + 1
            caption = (
                f"📦 *{product.name}*\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"💵 តម្លៃ៖ *${product.price}*\n"
                f"📌 ស្ថានភាព៖ *{product.get_status_display()}*\n"
                f"🏷️ ប្រភេទ៖ {cat_name}\n"
                f"🖼️ រូបភាព៖ {extra_count} សន្លឹក\n"
                f"📝 ពិពណ៌នា៖ {product.description or 'គ្មាន'}"
            )
            markup = InlineKeyboardMarkup(row_width=2)
            markup.add(
                InlineKeyboardButton("✏️ កែឈ្មោះ", callback_data=f"editname_{product.pk}"),
                InlineKeyboardButton("💲 កែតម្លៃ", callback_data=f"editprice_{product.pk}"),
                InlineKeyboardButton("🔄 ប្តូរស្តុក/Pre-Order", callback_data=f"togglestatus_{product.pk}"),
                InlineKeyboardButton("🗑️ លុបទំនិញនេះ", callback_data=f"delconfirm_{product.pk}"),
            )
            markup.add(InlineKeyboardButton("🔙 ត្រឡប់ទៅបញ្ជីទំនិញ", callback_data="plist_0"))

            with open(product.image.path, 'rb') as photo:
                bot.send_photo(chat_id, photo, caption=caption, reply_markup=markup, parse_mode='Markdown')

        @bot.callback_query_handler(func=lambda call: call.data.startswith('manage_'))
        def manage_single_product(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            product = Product.objects.filter(pk=pk).first()
            bot.answer_callback_query(call.id)
            if not product:
                bot.send_message(call.message.chat.id, "⚠️ រកមិនឃើញទំនិញនេះទេ!")
                return
            bot.delete_message(call.message.chat.id, call.message.message_id)
            send_product_manage_card(call.message.chat.id, product)

        # --- ប្តូរស្ថានភាព ស្តុក / Pre-Order ភ្លាមៗ ---
        @bot.callback_query_handler(func=lambda call: call.data.startswith('togglestatus_'))
        def toggle_product_status(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            product = Product.objects.filter(pk=pk).first()
            if not product:
                return
            product.status = 'pre_order' if product.status == 'in_stock' else 'in_stock'
            product.save()
            bot.answer_callback_query(call.id, f"បានប្តូរទៅជា៖ {product.get_status_display()}")
            bot.delete_message(call.message.chat.id, call.message.message_id)
            send_product_manage_card(call.message.chat.id, product)

        # --- កែឈ្មោះទំនិញ ---
        @bot.callback_query_handler(func=lambda call: call.data.startswith('editname_'))
        def ask_edit_name(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            bot.answer_callback_query(call.id)
            msg = bot.send_message(call.message.chat.id, "✏️ សូមវាយ **ឈ្មោះថ្មី** សម្រាប់ទំនិញនេះ៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, save_edited_name, pk)

        def save_edited_name(message, pk):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            product = Product.objects.filter(pk=pk).first()
            if product:
                product.name = message.text.strip()
                product.save()
                bot.send_message(message.chat.id, f"✅ បានប្តូរឈ្មោះទៅជា **{product.name}** ជោគជ័យ!", parse_mode='Markdown')
                send_product_manage_card(message.chat.id, product)

        # --- កែតម្លៃទំនិញ ---
        @bot.callback_query_handler(func=lambda call: call.data.startswith('editprice_'))
        def ask_edit_price(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            bot.answer_callback_query(call.id)
            msg = bot.send_message(call.message.chat.id, "💲 សូមវាយ **តម្លៃថ្មី** (ឧទាហរណ៍៖ 25.00)៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, save_edited_price, pk)

        def save_edited_price(message, pk):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            try:
                new_price = float(message.text)
                product = Product.objects.filter(pk=pk).first()
                if product:
                    product.price = new_price
                    product.save()
                    bot.send_message(message.chat.id, f"✅ បានប្តូរតម្លៃទៅជា **${product.price}** ជោគជ័យ!", parse_mode='Markdown')
                    send_product_manage_card(message.chat.id, product)
            except ValueError:
                msg = bot.reply_to(message, "⚠️ តម្លៃមិនត្រឹមត្រូវ! សូមបញ្ចូលជាលេខម្តងទៀត៖")
                bot.register_next_step_handler(msg, save_edited_price, pk)

        # --- លុបទំនិញ ---
        @bot.callback_query_handler(func=lambda call: call.data.startswith('delconfirm_'))
        def confirm_delete_product(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            markup = InlineKeyboardMarkup()
            markup.row(
                InlineKeyboardButton("✅ បាទ/ចាស លុបចោល", callback_data=f"deldo_{pk}"),
                InlineKeyboardButton("❌ ទេ រក្សាទុក", callback_data=f"manage_{pk}")
            )
            bot.answer_callback_query(call.id)
            bot.edit_message_caption("⚠️ *តើអ្នកពិតជាចង់លុបទំនិញនេះចេញពីហាងមែនទេ?*", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

        @bot.callback_query_handler(func=lambda call: call.data.startswith('deldo_'))
        def execute_delete_product(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[1])
            product = Product.objects.filter(pk=pk).first()
            if product:
                name = product.name
                product.delete()
                bot.answer_callback_query(call.id, "បានលុបទំនិញរួចរាល់!")
                bot.delete_message(call.message.chat.id, call.message.message_id)
                bot.send_message(call.message.chat.id, f"🗑️ បានលុបទំនិញ **{name}** ចេញពី Website ជោគជ័យ!", parse_mode='Markdown', reply_markup=get_main_menu())

        # =====================================================================
        # ៣. បង្កើតប្រភេទទំនិញ (Category)
        # =====================================================================
        @bot.message_handler(func=lambda m: m.text in ["🏷️ បង្កើតប្រភេទទំនិញ", "/addcat"])
        def start_add_category(message):
            if not is_admin(message.from_user.id):
                return
            msg = bot.send_message(message.chat.id, "🏷️ សូមបញ្ចូល **ឈ្មោះប្រភេទទំនិញ (Category)**៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, save_category)

        def save_category(message):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            cat, _ = Category.objects.get_or_create(name=message.text.strip())
            bot.send_message(message.chat.id, f"✅ បានបង្កើតប្រភេទទំនិញ **{cat.name}** រួចរាល់!", parse_mode='Markdown', reply_markup=get_main_menu())

        # =====================================================================
        # ៤. គ្រប់គ្រង Banner (បន្ថែម / ប្តូរទី 1, 2, 3 / លុបម្តងមួយ ឬលុបទាំងអស់)
        # =====================================================================
        def show_banner_dashboard(chat_id):
            banners = list(Banner.objects.filter(is_active=True).order_by('id'))
            count = len(banners)

            markup = InlineKeyboardMarkup(row_width=2)

            if count < 3:
                markup.add(InlineKeyboardButton(f"➕ បន្ថែម Banner ថ្មី ({count}/3)", callback_data="banner_add"))

            for idx, b in enumerate(banners, start=1):
                markup.row(
                    InlineKeyboardButton(f"🔄 ប្តូររូបទី {idx}", callback_data=f"banner_rep_{b.pk}_{idx}"),
                    InlineKeyboardButton(f"🗑️ លុបទី {idx}", callback_data=f"banner_del_{b.pk}")
                )

            if count >= 2:
                markup.add(InlineKeyboardButton(f"💥 លុប Banner ទាំង {count} រូប", callback_data="banner_del_all_confirm"))

            text = (
                f"🖼️ *ការគ្រប់គ្រង Banner (បច្ចុប្បន្នមាន {count}/3 រូប)*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "• ចុច **🔄 ប្តូររូបទី...** ដើម្បីប្តូររូបភាពថ្មីជំនួសរូបចាស់\n"
                "• ចុច **🗑️ លុបទី...** ដើម្បីលុបម្តងមួយ\n"
                "• ចុច **💥 លុបទាំងអស់** ដើម្បីសម្អាតចេញទាំង ៣ រូប"
            )
            bot.send_message(chat_id, text, reply_markup=markup, parse_mode='Markdown')

        @bot.message_handler(func=lambda m: m.text in ["🖼️ ប្តូរ Banner", "/banner"])
        def manage_banners_menu(message):
            if not is_admin(message.from_user.id):
                return
            show_banner_dashboard(message.chat.id)

        @bot.callback_query_handler(func=lambda call: call.data == 'banner_add')
        def ask_new_banner_photo(call):
            if not is_admin(call.from_user.id):
                return
            bot.answer_callback_query(call.id)
            if Banner.objects.filter(is_active=True).count() >= 3:
                bot.send_message(call.message.chat.id, "⚠️ គ្រប់ ៣ រូបហើយ! សូមចុច «🔄 ប្តូររូប» ឬ «🗑️ លុប»។")
                return
            msg = bot.send_message(call.message.chat.id, "📸 សូមផ្ញើ **រូបភាព Banner ថ្មី** មក៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, save_banner, None)

        @bot.callback_query_handler(func=lambda call: call.data.startswith('banner_rep_'))
        def ask_replace_banner_photo(call):
            if not is_admin(call.from_user.id):
                return
            parts = call.data.split('_')
            pk = int(parts[2])
            idx = parts[3]
            bot.answer_callback_query(call.id)
            msg = bot.send_message(call.message.chat.id, f"🔄 សូមផ្ញើរូបភាពថ្មីដើម្បីជំនួស **Banner ទី {idx}**៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, save_banner, pk)

        def save_banner(message, replace_pk=None):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            if not message.photo:
                msg = bot.reply_to(message, "⚠️ សូមផ្ញើជារូបភាព! ព្យាយាមម្តងទៀត៖")
                bot.register_next_step_handler(msg, save_banner, replace_pk)
                return

            file_info = bot.get_file(message.photo[-1].file_id)
            downloaded_file = bot.download_file(file_info.file_path)

            if replace_pk:
                banner = Banner.objects.filter(pk=replace_pk).first()
                if banner:
                    banner.image.save("banner.jpg", ContentFile(downloaded_file), save=True)
                    bot.send_message(message.chat.id, "✅ បានប្តូររូបភាព Banner ថ្មីជោគជ័យ!", reply_markup=get_main_menu())
                    show_banner_dashboard(message.chat.id)
                    return

            if Banner.objects.filter(is_active=True).count() >= 3:
                bot.send_message(message.chat.id, "⚠️ គ្រប់ចំនួន ៣ រូបហើយ!", reply_markup=get_main_menu())
                return

            banner = Banner()
            banner.image.save("banner.jpg", ContentFile(downloaded_file), save=True)
            bot.send_message(message.chat.id, "✅ បានបន្ថែម Banner ជោគជ័យ!", reply_markup=get_main_menu())
            show_banner_dashboard(message.chat.id)

        @bot.callback_query_handler(func=lambda call: call.data.startswith('banner_del_') and not call.data.startswith('banner_del_all'))
        def delete_single_banner(call):
            if not is_admin(call.from_user.id):
                return
            pk = int(call.data.split('_')[2])
            Banner.objects.filter(pk=pk).delete()
            bot.answer_callback_query(call.id, "បានលុប Banner រួចរាល់!")
            bot.delete_message(call.message.chat.id, call.message.message_id)
            show_banner_dashboard(call.message.chat.id)

        @bot.callback_query_handler(func=lambda call: call.data == 'banner_del_all_confirm')
        def confirm_delete_all_banners(call):
            if not is_admin(call.from_user.id):
                return
            markup = InlineKeyboardMarkup()
            markup.row(
                InlineKeyboardButton("✅ បាទ/ចាស លុបទាំងអស់", callback_data="banner_del_all_do"),
                InlineKeyboardButton("❌ ទេ រក្សាទុក", callback_data="banner_back")
            )
            bot.answer_callback_query(call.id)
            bot.edit_message_text("⚠️ *តើអ្នកពិតជាចង់លុប Banner ទាំងអស់ចេញមែនទេ?*", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='Markdown')

        @bot.callback_query_handler(func=lambda call: call.data == 'banner_del_all_do')
        def execute_delete_all_banners(call):
            if not is_admin(call.from_user.id):
                return
            Banner.objects.filter(is_active=True).delete()
            bot.answer_callback_query(call.id, "បានលុប Banner ទាំងអស់រួចរាល់!")
            bot.delete_message(call.message.chat.id, call.message.message_id)
            show_banner_dashboard(call.message.chat.id)

        @bot.callback_query_handler(func=lambda call: call.data == 'banner_back')
        def back_to_banner_menu(call):
            if not is_admin(call.from_user.id):
                return
            bot.answer_callback_query(call.id)
            bot.delete_message(call.message.chat.id, call.message.message_id)
            show_banner_dashboard(call.message.chat.id)

        # =====================================================================
        # ៥. បញ្ចូលទំនិញថ្មី (ដាក់រូបបានដល់ ៨ សន្លឹក)
        # =====================================================================
        @bot.message_handler(func=lambda m: m.text in ["➕ បញ្ចូលទំនិញថ្មី", "/add"])
        def start_add_product(message):
            if not is_admin(message.from_user.id):
                return
            user_data[message.chat.id] = {'photos': []}
            categories = Category.objects.all()
            if categories.exists():
                markup = InlineKeyboardMarkup(row_width=2)
                btns = [InlineKeyboardButton(cat.name, callback_data=f"cat_{cat.pk}") for cat in categories]
                markup.add(*btns)
                markup.add(InlineKeyboardButton("⏭️ មិនរើសប្រភេទ (Skip)", callback_data="cat_none"))
                bot.send_message(message.chat.id, "១️⃣ សូមជ្រើសរើស **ប្រភេទទំនិញ**៖", reply_markup=markup, parse_mode='Markdown')
            else:
                msg = bot.send_message(message.chat.id, "១️⃣ សូមបញ្ចូល **ឈ្មោះទំនិញ**៖", parse_mode='Markdown')
                bot.register_next_step_handler(msg, process_name_step)

        @bot.callback_query_handler(func=lambda call: call.data.startswith('cat_'))
        def callback_category(call):
            chat_id = call.message.chat.id
            if chat_id not in user_data:
                return
            cat_val = call.data.split('_')[1]
            user_data[chat_id]['category_id'] = None if cat_val == 'none' else int(cat_val)
            bot.answer_callback_query(call.id)
            bot.edit_message_text("១️⃣ បានជ្រើសរើសប្រភេទទំនិញ ✅", chat_id, call.message.message_id)
            msg = bot.send_message(chat_id, "២️⃣ សូមបញ្ចូល **ឈ្មោះទំនិញ**៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, process_name_step)

        def process_name_step(message):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            chat_id = message.chat.id
            user_data[chat_id]['name'] = message.text
            msg = bot.send_message(chat_id, "៣️⃣ សូមបញ្ចូល **តម្លៃទំនិញ** (ឧទាហរណ៍៖ 15.50)៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, process_price_step)

        def process_price_step(message):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            chat_id = message.chat.id
            try:
                user_data[chat_id]['price'] = float(message.text)
                markup = InlineKeyboardMarkup()
                markup.row(
                    InlineKeyboardButton("✅ មានក្នុងស្តុក", callback_data="status_in_stock"),
                    InlineKeyboardButton("⏳ Pre-Order", callback_data="status_pre_order")
                )
                bot.send_message(chat_id, "៤️⃣ សូមជ្រើសរើស **ស្ថានភាពទំនិញ**៖", reply_markup=markup, parse_mode='Markdown')
            except ValueError:
                msg = bot.reply_to(message, "⚠️ តម្លៃមិនត្រឹមត្រូវ! សូមបញ្ចូលជាលេខម្តងទៀត៖")
                bot.register_next_step_handler(msg, process_price_step)

        @bot.callback_query_handler(func=lambda call: call.data.startswith('status_'))
        def callback_status(call):
            chat_id = call.message.chat.id
            if chat_id not in user_data:
                return
            status_val = 'in_stock' if call.data == 'status_in_stock' else 'pre_order'
            user_data[chat_id]['status'] = status_val
            bot.answer_callback_query(call.id)
            bot.edit_message_text("៤️⃣ បានរើសស្ថានភាពទំនិញ ✅", chat_id, call.message.message_id)
            msg = bot.send_message(chat_id, "៥️⃣ សូមបញ្ចូល **ការពិពណ៌នា (Description)** ឬវាយ `skip` ដើម្បីរំលង៖", parse_mode='Markdown')
            bot.register_next_step_handler(msg, process_description_step)

        def process_description_step(message):
            if message.text in ["❌ បោះបង់", "/cancel"]:
                return cancel_action(message)
            chat_id = message.chat.id
            user_data[chat_id]['description'] = "" if message.text.strip().lower() == 'skip' else message.text
            user_data[chat_id]['waiting_photos'] = True
            bot.send_message(
                chat_id,
                "៦️⃣ សូមផ្ញើ **រូបភាពទំនិញ** មក (អាចផ្ញើបានពី **១ ដល់ ៨ សន្លឹក**)\n"
                "👉 ពេលផ្ញើរួច សូមចុចប៊ូតុង **✅ រួចរាល់** ដើម្បីរក្សាទុក។",
                parse_mode='Markdown'
            )

        def finalize_product_save(chat_id):
            data = user_data.get(chat_id)
            if not data or not data.get('photos'):
                return None

            photos = data['photos'][:8]
            safe_name = "".join(c for c in data['name'] if c.isalnum() or c in (' ', '-', '_')).rstrip() or 'product'

            first_info = bot.get_file(photos[0])
            first_bytes = bot.download_file(first_info.file_path)

            product = Product(
                category_id=data.get('category_id'),
                name=data['name'],
                price=data['price'],
                status=data.get('status', 'in_stock'),
                description=data['description']
            )
            product.image.save(f"{safe_name}_1.jpg", ContentFile(first_bytes), save=True)

            for idx, file_id in enumerate(photos[1:], start=2):
                f_info = bot.get_file(file_id)
                f_bytes = bot.download_file(f_info.file_path)
                p_img = ProductImage(product=product)
                p_img.image.save(f"{safe_name}_{idx}.jpg", ContentFile(f_bytes), save=True)

            del user_data[chat_id]
            return product, len(photos)

        @bot.message_handler(content_types=['photo'], func=lambda m: user_data.get(m.chat.id, {}).get('waiting_photos'))
        def handle_product_photos(message):
            chat_id = message.chat.id
            data = user_data[chat_id]

            if len(data['photos']) >= 8:
                res = finalize_product_save(chat_id)
                if res:
                    product, count = res
                    bot.send_message(chat_id, f"✅ បានបញ្ចូលទំនិញ **{product.name}** ({count} រូប) ជោគជ័យ!", parse_mode='Markdown', reply_markup=get_main_menu())
                return

            data['photos'].append(message.photo[-1].file_id)
            count = len(data['photos'])

            if count == 8:
                res = finalize_product_save(chat_id)
                if res:
                    product, total = res
                    bot.send_message(chat_id, f"✅ បានទទួលគ្រប់ ៨ សន្លឹក និងរក្សាទុក **{product.name}** ជោគជ័យ!", parse_mode='Markdown', reply_markup=get_main_menu())
            else:
                markup = InlineKeyboardMarkup()
                markup.add(InlineKeyboardButton(f"✅ រួចរាល់ (Save ទាំង {count} រូប)", callback_data="save_photos_done"))
                bot.reply_to(
                    message,
                    f"📸 បានទទួលរូបទី **{count}/8**។ ផ្ញើរូបបន្ថែម ឬចុចប៊ូតុងខាងក្រោម៖",
                    reply_markup=markup,
                    parse_mode='Markdown'
                )

        @bot.callback_query_handler(func=lambda call: call.data == 'save_photos_done')
        def callback_save_done(call):
            chat_id = call.message.chat.id
            bot.answer_callback_query(call.id)
            res = finalize_product_save(chat_id)
            if res:
                product, count = res
                bot.edit_message_text(f"✅ បានរក្សាទុកទំនិញ **{product.name}** (${product.price}) ជាមួយរូបភាព **{count} សន្លឹក** ជោគជ័យ!", chat_id, call.message.message_id, parse_mode='Markdown')
                bot.send_message(chat_id, "👇 ជ្រើសរើសមុខងារបន្ទាប់៖", reply_markup=get_main_menu())

        bot.infinity_polling()