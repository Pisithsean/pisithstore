import urllib.parse
import telebot
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from .models import Product, Category, Banner, CustomerInterest, Review

def get_bot():
    return telebot.TeleBot(settings.TELEGRAM_BOT_TOKEN)

def home(request):
    if request.method == 'POST':
        try:
            rating = int(request.POST.get('rating', 5))
            rating = max(1, min(5, rating))
        except ValueError:
            rating = 5
        comment = request.POST.get('comment', '').strip()

        # ភ្ជាប់ទៅទំនិញដំបូងដោយស្វ័យប្រវត្តិ (ដើម្បីរក្សាទុកក្នុង Database)
        product = Product.objects.first()
        if product:
            Review.objects.create(
                product=product,
                customer_name="អតិថិជន",
                rating=rating,
                comment=comment
            )
        return redirect('home')

    categories = Category.objects.all()
    banners = list(Banner.objects.filter(is_active=True).order_by('-id')[:3])
    banners.reverse()
    selected_category = request.GET.get('category')

    products = Product.objects.all().order_by('-created_at')
    if selected_category:
        products = products.filter(category_id=selected_category)

    latest_reviews = Review.objects.order_by('-created_at')[:10]

    context = {
        'products': products,
        'categories': categories,
        'banners': banners,
        'selected_category': int(selected_category) if selected_category else None,
        'telegram_username': settings.TELEGRAM_USERNAME,
        'latest_reviews': latest_reviews,
    }
    return render(request, 'store/home.html', context)

def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    context = {
        'product': product,
        'telegram_username': settings.TELEGRAM_USERNAME,
    }
    return render(request, 'store/detail.html', context)

def order_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    status_label = product.get_status_display()

    CustomerInterest.objects.create(
        product=product,
        product_name=product.name,
        price=product.price,
        status_label=status_label
    )
    
    caption = (
        f"🛒 *មានភ្ញៀវចាប់អារម្មណ៍ទិញទំនិញ!*\n\n"
        f"📦 ទំនិញ៖ {product.name}\n"
        f"💵 តម្លៃ៖ ${product.price}\n"
        f"📌 ស្ថានភាព៖ {status_label}"
    )
    try:
        bot = get_bot()
        with open(product.image.path, 'rb') as photo:
            bot.send_photo(settings.TELEGRAM_ADMIN_ID, photo, caption=caption, parse_mode='Markdown')
    except Exception as e:
        print("Telegram Bot Error:", e)

    raw_text = f"សួស្តី! ខ្ញុំចង់កម្ម៉ង់ទិញ៖ {product.name} [{status_label}] (តម្លៃ ${product.price})"
    encoded_text = urllib.parse.quote(raw_text)
    return redirect(f"https://t.me/{settings.TELEGRAM_USERNAME}?text={encoded_text}")