from django.contrib import admin
from django.urls import path

from partners import views


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register, name='register'),
    path('realization/', views.realization, name='realization'),
    path('material/', views.material_calc, name='material_calc'),
    path('partners/add/', views.partner_add, name='partner_add'),
    path('discounts/', views.discounts, name='discounts'),
    path('users/create/', views.user_create, name='user_create'),
    path('users/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
]