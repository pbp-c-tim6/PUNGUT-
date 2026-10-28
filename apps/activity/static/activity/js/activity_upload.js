(() => {
  const input = document.getElementById('id_photo_file');
  const dropArea = document.getElementById('activity-upload-area');
  const preview = document.getElementById('activity-upload-preview');
  const previewImage = document.getElementById('activity-photo-preview');
  const fileName = document.getElementById('activity-photo-name');
  const error = document.getElementById('photo-upload-error');
  const removeButton = document.getElementById('activity-photo-remove');

  if (!input || !dropArea || !preview || !previewImage || !fileName || !error) {
    return;
  }

  const maxSize = 5 * 1024 * 1024;
  const allowedTypes = new Set(['image/jpeg', 'image/png']);
  let previewUrl = null;

  const clearPreview = () => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
    previewImage.removeAttribute('src');
    fileName.textContent = '';
    preview.hidden = true;
    dropArea.hidden = false;
  };

  const showError = (message) => {
    input.setCustomValidity(message);
    error.textContent = message;
    error.hidden = !message;
  };

  const showFile = (file) => {
    showError('');
    if (!file) {
      clearPreview();
      return;
    }

    if (!allowedTypes.has(file.type)) {
      showError('Pilih foto berformat JPG, JPEG, atau PNG.');
      clearPreview();
      return;
    }

    if (file.size > maxSize) {
      showError('Ukuran foto maksimal 5 MB.');
      clearPreview();
      return;
    }

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }
    previewUrl = URL.createObjectURL(file);
    previewImage.src = previewUrl;
    fileName.textContent = file.name;
    preview.hidden = false;
    dropArea.hidden = true;
  };

  input.addEventListener('change', () => showFile(input.files[0]));

  if (removeButton) {
    removeButton.addEventListener('click', () => {
      input.value = '';
      showError('');
      clearPreview();
    });
  }

  dropArea.addEventListener('dragover', (event) => {
    event.preventDefault();
    dropArea.classList.add('is-dragging');
  });

  dropArea.addEventListener('dragleave', () => {
    dropArea.classList.remove('is-dragging');
  });

  dropArea.addEventListener('drop', (event) => {
    event.preventDefault();
    dropArea.classList.remove('is-dragging');
    const file = event.dataTransfer.files[0];
    if (!file) {
      return;
    }

    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    showFile(file);
  });
})();
