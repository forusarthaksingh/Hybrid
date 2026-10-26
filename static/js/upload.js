/**
 * Hybrid Music Listener - Audio Upload JavaScript
 * Handles drag-and-drop, multi-file inspection, and real-time upload progress.
 */

function initAudioUpload() {
    const dropZone = document.getElementById('dropZone');
    const fileInput = document.getElementById('audioFileInput');
    const filesContainer = document.getElementById('selectedFilesContainer');
    const filesList = document.getElementById('selectedFilesList');
    const filesCount = document.getElementById('selectedFilesCount');
    const btnSubmit = document.getElementById('btnStartUpload');
    const uploadForm = document.getElementById('audioUploadForm');
    const progressWrapper = document.getElementById('uploadProgressWrapper');
    const progressBar = document.getElementById('uploadProgressBar');
    const percentText = document.getElementById('uploadPercentText');
    const statusText = document.getElementById('uploadStatusText');

    if (!dropZone || !fileInput || !uploadForm) return;
    if (dropZone.dataset.initialized === 'true') return;
    dropZone.dataset.initialized = 'true';

    let selectedFiles = [];

    // Drag-and-drop visual effects
    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.add('drag-over');
        });
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.remove('drag-over');
        });
    });

    // Handle dropped files
    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        if (dt && dt.files.length > 0) {
            handleNewFiles(dt.files);
        }
    });

    // Handle browsing files
    fileInput.addEventListener('change', () => {
        if (fileInput.files.length > 0) {
            handleNewFiles(fileInput.files);
        }
    });

    function handleNewFiles(files) {
        selectedFiles = Array.from(files);
        renderFilesList();
    }

    function renderFilesList() {
        if (selectedFiles.length === 0) {
            filesContainer.style.display = 'none';
            btnSubmit.disabled = true;
            return;
        }

        filesContainer.style.display = 'block';
        filesCount.textContent = selectedFiles.length;
        filesList.innerHTML = '';
        btnSubmit.disabled = false;

        selectedFiles.forEach((f, idx) => {
            const li = document.createElement('li');
            li.className = 'selected-file-item';
            const sizeMB = (f.size / (1024 * 1024)).toFixed(2);
            li.innerHTML = `
                <div class="file-info-cell">
                    <span class="file-name">${f.name}</span>
                    <span class="file-size">${sizeMB} MB</span>
                </div>
                <button type="button" class="file-remove-btn" title="Remove file">&times;</button>
            `;

            li.querySelector('.file-remove-btn').onclick = () => {
                selectedFiles.splice(idx, 1);
                renderFilesList();
            };

            filesList.appendChild(li);
        });
    }

    // Real-time AJAX upload with progress tracking
    uploadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        if (selectedFiles.length === 0) return;

        btnSubmit.disabled = true;
        progressWrapper.style.display = 'block';
        progressBar.style.width = '0%';
        percentText.textContent = '0%';
        statusText.textContent = 'Uploading files to Hybrid...';

        const formData = new FormData();
        formData.append('csrf_token', getCsrfToken());

        selectedFiles.forEach(file => {
            formData.append('audio_files', file);
        });

        const xhr = new XMLHttpRequest();
        xhr.open('POST', '/upload', true);
        xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
        xhr.setRequestHeader('X-CSRF-Token', getCsrfToken());

        xhr.upload.onprogress = (event) => {
            if (event.lengthComputable) {
                const percent = Math.round((event.loaded / event.total) * 100);
                progressBar.style.width = `${percent}%`;
                percentText.textContent = `${percent}%`;
                if (percent === 100) {
                    statusText.textContent = 'Extracting audio metadata & artwork...';
                }
            }
        };

        xhr.onload = () => {
            btnSubmit.disabled = false;
            let response = {};
            try {
                response = JSON.parse(xhr.responseText);
            } catch (err) {}

            if (xhr.status >= 200 && xhr.status < 300) {
                showToast(response.message || 'Files uploaded successfully!', 'success');
                setTimeout(() => {
                    if (window.navigateTo) {
                        window.navigateTo('/songs');
                    } else {
                        window.location.href = '/songs';
                    }
                }, 1000);
            } else {
                statusText.textContent = 'Upload failed.';
                showToast(response.error || 'Upload failed. Please check file formats and size.', 'error');
            }
        };

        xhr.onerror = () => {
            btnSubmit.disabled = false;
            statusText.textContent = 'Network error.';
            showToast('Network error while uploading audio files.', 'error');
        };

        xhr.send(formData);
    });
}

window.initAudioUpload = initAudioUpload;
document.addEventListener('DOMContentLoaded', initAudioUpload);
