from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import crm_views as v

router = DefaultRouter()
router.register('staff', v.StaffViewSet, basename='crm-staff')
router.register('audit-logs', v.AuditLogViewSet, basename='crm-audit-log')
router.register('products', v.CRMProductViewSet, basename='crm-product')
router.register('product-variants', v.ProductVariantViewSet, basename='crm-product-variant')
router.register('categories', v.CRMCategoryViewSet, basename='crm-category')
router.register('brands', v.CRMBrandViewSet, basename='crm-brand')
router.register('suppliers', v.CRMSupplierViewSet, basename='crm-supplier')
router.register('inventory', v.InventoryViewSet, basename='crm-inventory')
router.register('stock-movements', v.StockMovementViewSet, basename='crm-stock-movement')
router.register('warehouses', v.WarehouseViewSet, basename='crm-warehouse')
router.register('stock-transfers', v.StockTransferViewSet, basename='crm-stock-transfer')
router.register('purchase-orders', v.PurchaseOrderViewSet, basename='crm-purchase-order')
router.register('supplier-payments', v.SupplierPaymentViewSet, basename='crm-supplier-payment')
router.register('orders', v.CRMOrderViewSet, basename='crm-order')
router.register('returns', v.ReturnRequestViewSet, basename='crm-return')
router.register('customers', v.CRMCustomerViewSet, basename='crm-customer')
router.register('coupons', v.CouponViewSet, basename='crm-coupon')
router.register('promotions', v.PromotionViewSet, basename='crm-promotion')
router.register('banners', v.BannerViewSet, basename='crm-banner')
router.register('payments', v.CRMPaymentViewSet, basename='crm-payment')
router.register('refunds', v.RefundViewSet, basename='crm-refund')
router.register('expenses', v.ExpenseViewSet, basename='crm-expense')
router.register('shipping-zones', v.ShippingZoneViewSet, basename='crm-shipping-zone')
router.register('notification-templates', v.NotificationTemplateViewSet, basename='crm-notification-template')
router.register('card-settings', v.ProductCardSettingsViewSet, basename='crm-card-setting')
router.register('reviews', v.CRMProductReviewViewSet, basename='crm-review')

urlpatterns = [
    path('dashboard/', v.DashboardView.as_view(), name='crm-dashboard'),
    path('analytics/summary/', v.AnalyticsSummaryView.as_view(), name='crm-analytics-summary'),
    path('analytics/sales/', v.SalesAnalyticsView.as_view(), name='crm-analytics-sales'),
    path('analytics/top-products/', v.TopProductsView.as_view(), name='crm-analytics-top-products'),
    path('analytics/inventory-health/', v.InventoryHealthView.as_view(), name='crm-analytics-inventory-health'),
    path('finance/summary/', v.FinanceSummaryView.as_view(), name='crm-finance-summary'),
    path('cms/', v.CMSView.as_view(), name='crm-cms'),
    path('settings/', v.SiteSettingsView.as_view(), name='crm-settings'),
    path('', include(router.urls)),
]
