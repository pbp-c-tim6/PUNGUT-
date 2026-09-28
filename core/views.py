from django.shortcuts import redirect, render

def show_home(request):
    return render(request, "index.html")