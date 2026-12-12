from django.urls import path
from . import views
from .telegram_webhook import telegram_webhook

urlpatterns = [
    path('', views.home, name='home'),
    path('product/<int:pk>/', views.product_detail, name='product_detail'),
    path('order/<int:pk>/', views.order_product, name='order_product'),

    # Telegram Webhook
    path('telegram/webhook/', telegram_webhook, name='telegram_webhook'),
]