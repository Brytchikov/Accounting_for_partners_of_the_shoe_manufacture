from django.contrib import admin
from django.urls import path

from partners import views

urlpatterns = [
    # --- служебное ---
    path('admin/', admin.site.urls),

    # --- вход и регистрация ---
    path('', views.home, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register, name='register'),

    # --- разделы ---
    path('realization/', views.realization, name='realization'),
    path('material/', views.material_calc, name='material_calc'),
    path('discounts/', views.discounts, name='discounts'),

    # --- партнёры ---
    path('partners/add/', views.partner_add, name='partner_add'),
    path('partners/export/', views.partners_export, name='partner_export'),
    path('partners/edit/', views.partner_edit, name='partner_edit'),
    path('partners/<int:pk>/edit/', views.partner_edit, name='partner_edit_pk'),

    # --- пользователи ---
    path('users/create/', views.user_create, name='user_create'),
    path('users/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit_pk'),
]