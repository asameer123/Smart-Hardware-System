from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    AuditLog, Banner, Brand, Cart, Category, Coupon, CustomerActivity,
    CustomerAddress, CustomerNote, CustomerProfile, Expense, GoodsReceipt,
    Notification, NotificationTemplate, Order, OrderItem, OrderNote, OrderStatusHistory,
    Payment, PaymentAttempt, Product, ProductCardSettings, ProductImage,
    ProductReview, ProductVariant, Promotion, PurchaseOrder, PurchaseOrderItem,
    Refund, ReturnRequest, ShippingZone, StockMovement, StockReservation,
    StockTransfer, StockTransferItem, StorefrontSettings, Supplier,
    SupplierPayment, User, Warehouse, WishlistItem,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('email', 'username', 'role', 'is_staff', 'is_active')
    list_filter = ('role', 'is_staff', 'is_active')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Store profile', {'fields': ('role', 'phone', 'address', 'city', 'is_contractor')}),
    )


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent', 'product_count', 'is_active', 'sort_order')


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_active')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'contact', 'email', 'phone', 'is_active')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'category', 'price', 'cost_price', 'stock_quantity', 'is_active')
    list_filter = ('category', 'brand', 'is_active', 'is_featured')
    search_fields = ('sku', 'name', 'barcode')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'user', 'status', 'payment_status', 'total', 'created_at')
    list_filter = ('status', 'payment_status', 'payment_method')
    search_fields = ('order_number', 'shipping_phone', 'user__email')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


admin.site.register(OrderItem)
admin.site.register(OrderStatusHistory)
admin.site.register(OrderNote)
admin.site.register(Payment)
admin.site.register(PaymentAttempt)
admin.site.register(Refund)
admin.site.register(ReturnRequest)
admin.site.register(Cart)
admin.site.register(Notification)
admin.site.register(NotificationTemplate)
admin.site.register(Coupon)
admin.site.register(Promotion)
admin.site.register(Banner)
admin.site.register(ProductCardSettings)
admin.site.register(StorefrontSettings)
admin.site.register(ProductImage)
admin.site.register(ProductVariant)
admin.site.register(ProductReview)
admin.site.register(WishlistItem)
admin.site.register(Warehouse)
admin.site.register(StockMovement)
admin.site.register(StockReservation)
admin.site.register(StockTransfer)
admin.site.register(StockTransferItem)
admin.site.register(PurchaseOrder)
admin.site.register(PurchaseOrderItem)
admin.site.register(GoodsReceipt)
admin.site.register(SupplierPayment)
admin.site.register(Expense)
admin.site.register(CustomerProfile)
admin.site.register(CustomerAddress)
admin.site.register(CustomerNote)
admin.site.register(CustomerActivity)
admin.site.register(ShippingZone)
admin.site.register(AuditLog)
