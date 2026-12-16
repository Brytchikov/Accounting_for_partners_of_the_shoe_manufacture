from django.contrib import admin
from django.urls import path

from partners import views

urlpatterns = [
    # --- служебное ---
    path('admin/', admin.site.urls),

    # --- вход и регистрация (FBV) ---
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register, name='register'),

    # --- партнёры: CBV ---
    path('', views.PartnerListView.as_view(), name='home'),
    path('partners/add/', views.PartnerCreateView.as_view(), name='partner_add'),
    path('partners/export/', views.partners_export, name='partner_export'),
    path('partners/edit/', views.partner_edit_entry, name='partner_edit'),
    path('partners/<int:pk>/', views.PartnerDetailView.as_view(), name='partner_detail'),
    path('partners/<int:pk>/edit/', views.PartnerUpdateView.as_view(), name='partner_edit_pk'),

    # --- разделы (FBV) ---
    path('realization/', views.realization, name='realization'),
    path('material/', views.material_calc, name='material_calc'),
    path('discounts/', views.discounts, name='discounts'),

    # --- пользователи (FBV) ---
    path('users/create/', views.user_create, name='user_create'),
    path('users/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit_pk'),
]
