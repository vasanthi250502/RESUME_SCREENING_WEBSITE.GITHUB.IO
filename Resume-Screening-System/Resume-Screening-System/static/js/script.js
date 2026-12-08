/* Interactive enhancements for TalentPulse HR */

document.addEventListener("DOMContentLoaded", () => {
    const menuBtn = document.getElementById("mobileMenuBtn");
    const sidebar = document.getElementById("sidebar");
    const overlay = document.getElementById("sidebarOverlay");

    if (menuBtn && sidebar && overlay) {
        const closeSidebar = () => {
            sidebar.classList.remove("open");
            overlay.classList.remove("open");
        };
        menuBtn.addEventListener("click", () => {
            sidebar.classList.toggle("open");
            overlay.classList.toggle("open");
        });
        overlay.addEventListener("click", closeSidebar);
    }

    document.querySelectorAll("[data-dismiss-alert]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const alertEl = btn.closest(".alert");
            if (alertEl) {
                alertEl.remove();
            }
        });
    });

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            const message = form.getAttribute("data-confirm") || "Are you sure?";
            if (!window.confirm(message)) {
                event.preventDefault();
            }
        });
    });

    const dropzone = document.getElementById("resumeDropzone");
    const fileInput = document.getElementById("resumeFileInput");
    const fileListContainer = document.getElementById("selectedFilesList");
    const uploadForm = document.getElementById("resumeUploadForm");
    const uploadSubmitBtn = document.getElementById("uploadSubmitBtn");

    function formatSize(bytes) {
        if (bytes < 1024) return `${bytes} B`;
        if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
        return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    }

    function renderSelectedFiles(files) {
        if (!fileListContainer) return;
        fileListContainer.innerHTML = "";
        if (!files || files.length === 0) return;

        Array.from(files).forEach((file) => {
            const ext = file.name.split(".").pop().toLowerCase();
            const validExt = ext === "pdf" || ext === "docx";
            const validSize = file.size > 0 && file.size <= 10 * 1024 * 1024;

            const item = document.createElement("div");
            item.className = "selected-file-item";

            const left = document.createElement("div");
            const strong = document.createElement("strong");
            strong.textContent = file.name;
            const meta = document.createElement("span");
            meta.className = "text-muted";
            meta.textContent = ` (${formatSize(file.size)})`;
            left.appendChild(strong);
            left.appendChild(meta);

            const badge = document.createElement("span");
            if (!validExt) {
                badge.className = "badge badge-rejected";
                badge.textContent = "Unsupported type";
            } else if (!validSize) {
                badge.className = "badge badge-rejected";
                badge.textContent = "Invalid size";
            } else {
                badge.className = "badge badge-screened";
                badge.textContent = `${ext.toUpperCase()} ready`;
            }

            item.appendChild(left);
            item.appendChild(badge);
            fileListContainer.appendChild(item);
        });
    }

    if (dropzone && fileInput) {
        dropzone.addEventListener("click", () => fileInput.click());

        dropzone.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInput.click();
            }
        });

        fileInput.addEventListener("change", () => {
            renderSelectedFiles(fileInput.files);
        });

        ["dragenter", "dragover"].forEach((evt) => {
            dropzone.addEventListener(evt, (e) => {
                e.preventDefault();
                dropzone.classList.add("dragover");
            });
        });

        ["dragleave", "drop"].forEach((evt) => {
            dropzone.addEventListener(evt, (e) => {
                e.preventDefault();
                dropzone.classList.remove("dragover");
            });
        });

        dropzone.addEventListener("drop", (e) => {
            if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                fileInput.files = e.dataTransfer.files;
                renderSelectedFiles(fileInput.files);
            }
        });
    }

    if (uploadForm && uploadSubmitBtn) {
        uploadForm.addEventListener("submit", () => {
            if (fileInput && fileInput.files && fileInput.files.length > 0) {
                uploadSubmitBtn.disabled = true;
                uploadSubmitBtn.textContent = "Screening Resumes...";
            }
        });
    }
});
