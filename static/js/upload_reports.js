
/* =====================================================
   DATUS INTERNATIONAL SCHOOL
   IB PYP REPORT DELIVERY SYSTEM

   FILE: upload_reports.js
   DESCRIPTION: Multiple PDF upload interactions
===================================================== */

document.addEventListener("DOMContentLoaded", function () {

    "use strict";


    /* =================================================
       01. PAGE ELEMENTS
    ================================================= */

    const form = document.getElementById(
        "reportUploadForm"
    );

    if (!form) {

        return;

    }

    const dropzone = document.getElementById(
        "pdfDropzone"
    );

    const fileInput = form.querySelector(
        'input[type="file"][name="pdfs"]'
    );

    const selectedSection = document.getElementById(
        "selectedPdfFiles"
    );

    const fileList = document.getElementById(
        "pdfFileList"
    );

    const fileSummary = document.getElementById(
        "pdfFileSummary"
    );

    const emptyState = document.getElementById(
        "emptyPdfFiles"
    );

    const clearButton = document.getElementById(
        "clearPdfFiles"
    );

    const fileError = document.getElementById(
        "pdfFileError"
    );

    const submitButton = document.getElementById(
        "processPdfButton"
    );

    const buttonText = document.getElementById(
        "processPdfButtonText"
    );


    /* =================================================
       02. VERIFY REQUIRED ELEMENTS
    ================================================= */

    if (
        !dropzone ||
        !fileInput ||
        !selectedSection ||
        !fileList ||
        !fileSummary ||
        !emptyState ||
        !clearButton ||
        !fileError ||
        !submitButton ||
        !buttonText
    ) {

        return;

    }


    /* =================================================
       03. BROWSER FEATURE SUPPORT
    ================================================= */

    try {

        const testTransfer = new DataTransfer();

        fileInput.files = testTransfer.files;

    } catch (error) {

        // Keep the native Django file input available
        // if advanced file management is unsupported.

        return;

    }


    /* =================================================
       04. INITIAL PAGE STATE
    ================================================= */

    let selectedFiles = [];

    let isSubmitting = false;

    fileInput.setAttribute(
        "accept",
        ".pdf,application/pdf"
    );

    fileInput.multiple = true;

    form.classList.add("upload-enhanced");

    submitButton.disabled = true;


    /* =================================================
       05. FORMAT FILE SIZE
    ================================================= */

    function formatFileSize(bytes) {

        if (bytes === 0) {

            return "0 Bytes";

        }

        const units = [
            "Bytes",
            "KB",
            "MB",
            "GB"
        ];

        const index = Math.min(
            Math.floor(
                Math.log(bytes) / Math.log(1024)
            ),
            units.length - 1
        );

        const size = bytes / Math.pow(1024, index);

        return (
            size.toFixed(index === 0 ? 0 : 2)
            + " "
            + units[index]
        );

    }


    /* =================================================
       06. FILE IDENTIFICATION
    ================================================= */

    function getFileKey(file) {

        return [
            file.name,
            file.size,
            file.lastModified
        ].join("|");

    }


    /* =================================================
       07. PDF FILE VALIDATION
    ================================================= */

    function validateFile(file) {

        if (!file) {

            return "No file was selected.";

        }

        if (!file.name.toLowerCase().endsWith(".pdf")) {

            return (
                file.name
                + " is not a supported PDF file."
            );

        }

        if (file.size === 0) {

            return (
                file.name
                + " is empty."
            );

        }

        return null;

    }


    /* =================================================
       08. DISPLAY FILE ERRORS
    ================================================= */

    function showError(message) {

        fileError.textContent = message;

        fileError.hidden = false;

    }

    function clearError() {

        fileError.textContent = "";

        fileError.hidden = true;

    }


    /* =================================================
       09. SYNCHRONIZE DJANGO FILE INPUT
    ================================================= */

    function syncFileInput() {

        const transfer = new DataTransfer();

        selectedFiles.forEach(function (file) {

            transfer.items.add(file);

        });

        fileInput.files = transfer.files;

    }


    /* =================================================
       10. ADD PDF FILES
    ================================================= */

    function addFiles(files) {

        if (isSubmitting) {

            syncFileInput();

            return;

        }

        clearError();

        const errors = [];

        const existingKeys = new Set(
            selectedFiles.map(getFileKey)
        );

        Array.from(files).forEach(function (file) {

            const error = validateFile(file);

            if (error) {

                errors.push(error);

                return;

            }

            const key = getFileKey(file);

            if (existingKeys.has(key)) {

                errors.push(
                    file.name + " is already selected."
                );

                return;

            }

            selectedFiles.push(file);

            existingKeys.add(key);

        });

        syncFileInput();

        renderFiles();

        if (errors.length > 0) {

            showError(errors.join(" "));

        }

    }


    /* =================================================
       11. CREATE INDIVIDUAL FILE ROW
    ================================================= */

    function createFileRow(file, index) {

        const row = document.createElement("div");

        row.className = "upload-file-row";


        /* 11.1 PDF ICON */

        const iconContainer = document.createElement("div");

        iconContainer.className = "upload-file-row-icon";

        const pdfIcon = document.createElement("i");

        pdfIcon.className = "fa-solid fa-file-pdf";

        pdfIcon.setAttribute("aria-hidden", "true");

        iconContainer.appendChild(pdfIcon);


        /* 11.2 FILE DETAILS */

        const details = document.createElement("div");

        details.className = "upload-file-details";

        const name = document.createElement("strong");

        name.textContent = file.name;

        const size = document.createElement("span");

        size.textContent = (
            formatFileSize(file.size)
            + " · PDF document"
        );

        details.appendChild(name);

        details.appendChild(size);


        /* 11.3 FILE SELECTION INDICATOR */

        const readyIcon = document.createElement("i");

        readyIcon.className = (
            "fa-solid fa-circle-check upload-file-ready"
        );

        readyIcon.setAttribute("aria-hidden", "true");

        readyIcon.title = "Selected for processing";


        /* 11.4 REMOVE FILE BUTTON */

        const removeButton = document.createElement("button");

        removeButton.type = "button";

        removeButton.className = "upload-remove-file";

        removeButton.setAttribute(
            "aria-label",
            "Remove " + file.name
        );

        removeButton.title = "Remove file";

        removeButton.disabled = isSubmitting;

        const removeIcon = document.createElement("i");

        removeIcon.className = "fa-solid fa-trash-can";

        removeIcon.setAttribute("aria-hidden", "true");

        removeButton.appendChild(removeIcon);

        removeButton.addEventListener("click", function () {

            removeFile(index);

        });


        /* 11.5 ASSEMBLE FILE ROW */

        row.appendChild(iconContainer);

        row.appendChild(details);

        row.appendChild(readyIcon);

        row.appendChild(removeButton);

        return row;

    }


    /* =================================================
       12. RENDER SELECTED FILES
    ================================================= */

    function renderFiles() {

        fileList.replaceChildren();

        const count = selectedFiles.length;

        const totalSize = selectedFiles.reduce(
            function (total, file) {

                return total + file.size;

            },
            0
        );

        if (count === 0) {

            selectedSection.hidden = true;

            emptyState.hidden = false;

            dropzone.classList.remove("has-files");

            submitButton.disabled = true;

            fileSummary.textContent = "0 files selected";

            return;

        }

        selectedSection.hidden = false;

        emptyState.hidden = true;

        dropzone.classList.add("has-files");

        submitButton.disabled = isSubmitting;

        fileSummary.textContent = (
            count
            + (count === 1 ? " file selected" : " files selected")
            + " · "
            + formatFileSize(totalSize)
            + " total"
        );

        selectedFiles.forEach(function (file, index) {

            const row = createFileRow(file, index);

            fileList.appendChild(row);

        });

    }


    /* =================================================
       13. REMOVE INDIVIDUAL PDF FILE
    ================================================= */

    function removeFile(index) {

        if (isSubmitting) {

            return;

        }

        selectedFiles.splice(index, 1);

        syncFileInput();

        clearError();

        renderFiles();

        if (selectedFiles.length === 0) {

            fileInput.focus();

        } else {

            const buttons = fileList.querySelectorAll(
                ".upload-remove-file"
            );

            const nextIndex = Math.min(
                index,
                buttons.length - 1
            );

            if (buttons[nextIndex]) {

                buttons[nextIndex].focus();

            }

        }

    }


    /* =================================================
       14. CLEAR ALL PDF FILES
    ================================================= */

    function clearFiles() {

        if (isSubmitting) {

            return;

        }

        selectedFiles = [];

        syncFileInput();

        clearError();

        renderFiles();

        fileInput.focus();

    }

    clearButton.addEventListener(
        "click",
        clearFiles
    );


    /* =================================================
       15. BROWSE PDF FILES EVENT
    ================================================= */

    fileInput.addEventListener("change", function () {

        const newFiles = Array.from(fileInput.files);

        if (newFiles.length > 0) {

            addFiles(newFiles);

        } else {

            syncFileInput();

        }

    });


    /* =================================================
       16. DRAG AND DROP EVENTS
    ================================================= */

    let dragCounter = 0;

    dropzone.addEventListener("dragenter", function (event) {

        event.preventDefault();

        event.stopPropagation();

        if (isSubmitting) {

            return;

        }

        dragCounter += 1;

        dropzone.classList.add("is-dragging");

    });

    dropzone.addEventListener("dragover", function (event) {

        event.preventDefault();

        event.stopPropagation();

        if (event.dataTransfer) {

            event.dataTransfer.dropEffect = (
                isSubmitting ? "none" : "copy"
            );

        }

    });

    dropzone.addEventListener("dragleave", function (event) {

        event.preventDefault();

        event.stopPropagation();

        dragCounter = Math.max(
            0,
            dragCounter - 1
        );

        if (dragCounter === 0) {

            dropzone.classList.remove("is-dragging");

        }

    });

    dropzone.addEventListener("drop", function (event) {

        event.preventDefault();

        event.stopPropagation();

        dragCounter = 0;

        dropzone.classList.remove("is-dragging");

        if (isSubmitting) {

            return;

        }

        const files = event.dataTransfer.files;

        if (files.length > 0) {

            addFiles(files);

        }

    });


    /* =================================================
       17. PREVENT FILE CHANGES DURING PROCESSING
    ================================================= */

    fileInput.addEventListener("click", function (event) {

        if (isSubmitting) {

            event.preventDefault();

        }

    });


    /* =================================================
       18. FORM SUBMISSION VALIDATION
    ================================================= */

    form.addEventListener("submit", function (event) {

        if (isSubmitting) {

            event.preventDefault();

            return;

        }

        if (selectedFiles.length === 0) {

            event.preventDefault();

            showError(
                "Please select at least one PDF report."
            );

            return;

        }

        for (const file of selectedFiles) {

            const error = validateFile(file);

            if (error) {

                event.preventDefault();

                showError(error);

                return;

            }

        }

        syncFileInput();

        clearError();


        /* =============================================
           18.1 PROCESSING STATE
        ============================================= */

        isSubmitting = true;

        submitButton.disabled = true;

        clearButton.disabled = true;

        form.setAttribute("aria-busy", "true");

        form.querySelectorAll(
            ".upload-remove-file"
        ).forEach(function (button) {

            button.disabled = true;

        });


        /* =============================================
           18.2 PROCESSING BUTTON INDICATOR
        ============================================= */

        buttonText.textContent = "Processing PDF Files...";

        const icon = submitButton.querySelector("i");

        if (icon) {

            icon.className = "fa-solid fa-spinner fa-spin";

        }

    });


    /* =================================================
       19. RESTORE STATE AFTER BROWSER NAVIGATION
    ================================================= */

    window.addEventListener("pageshow", function () {

        isSubmitting = false;

        clearButton.disabled = false;

        form.removeAttribute("aria-busy");

        buttonText.textContent = "Process PDF Files";

        const icon = submitButton.querySelector("i");

        if (icon) {

            icon.className = "fa-solid fa-gears";

        }

        selectedFiles = Array.from(fileInput.files);

        renderFiles();

    });


    /* =================================================
       20. INITIAL FILE LIST
    ================================================= */

    renderFiles();


    /* =================================================
       21. SCROLL TO PROCESSING RESULTS
    ================================================= */

    const results = document.getElementById(
        "uploadResults"
    );

    if (results) {

        const reduceMotion = window.matchMedia(
            "(prefers-reduced-motion: reduce)"
        ).matches;

        results.scrollIntoView({

            behavior: reduceMotion ? "auto" : "smooth",

            block: "start"

        });

    }

});


/* =====================================================
   END OF UPLOAD_REPORTS.JS

   DATUS INTERNATIONAL SCHOOL
   IB PYP REPORT DELIVERY SYSTEM
===================================================== */
