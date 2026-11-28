from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .excel.importer import run_batch
from .forms import ImportExcelForm
from .models import ImportBatch


@login_required
def import_list(request):
    if request.method == 'POST':
        form = ImportExcelForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data['file']
            batch = ImportBatch.objects.create(
                file=upload, original_filename=upload.name, uploaded_by=request.user,
            )
            run_batch(batch)
            return redirect('entities:import_detail', pk=batch.pk)
    else:
        form = ImportExcelForm()

    return render(request, 'entities/import_list.html', {'form': form})


@login_required
def import_history(request):
    paginator = Paginator(ImportBatch.objects.select_related('uploaded_by'), 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'entities/import_history.html', {'page_obj': page_obj})


@login_required
def import_detail(request, pk):
    batch = get_object_or_404(ImportBatch, pk=pk)
    return render(request, 'entities/import_detail.html', {'batch': batch})
