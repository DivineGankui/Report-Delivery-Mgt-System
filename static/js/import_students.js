
/* =====================================================
   DATUS INTERNATIONAL SCHOOL
   IB PYP REPORT DELIVERY SYSTEM

   FILE: import_students.js
   DESCRIPTION: Excel upload interactions
===================================================== */

document.addEventListener("DOMContentLoaded", function () {

    "use strict";


    /* =================================================
       01. PAGE ELEMENTS
    ================================================= */

    const form = document.getElementById(
        "studentImportForm"
    );

    const dropzone = document.getElementById(
        "excelDropzone"
    );

    const fileInput = document.getElementById(
        "excelWorkbook"
    );

    const selectedFile = document.getElementById(
        "selectedExcelFile"
    );

    const fileName = document.getElementById(
        "selectedFileName"
    );

    const fileSize = document.getElementById(
        "selectedFileSize"
    );

    const removeButton = document.getElementById(
        "removeExcelFile"
    );

    const fileError = document.getElementById(
        "excelFileError"
    );

    const submitButton = document.getElementById(
        "importSubmitButton"
    );

    const buttonText = document.getElementById(
        "importButtonText"
    );


    /* =================================================
       02. VERIFY PAGE ELEMENTS
    ================================================= */

    if (
        !form ||
        !dropzone ||
        !fileInput ||
        !selectedFile ||
        !fileName ||
        !fileSize ||
        !removeButton ||
        !fileError ||
        !submitButton ||
        !buttonText
    ) {

        return;

    }


    /* =================================================
       03. INITIAL FORM STATE
    ================================================= */

    let isSubmitting = false;

    submitButton.disabled = true;


    /* =================================================
       04. FORMAT FILE SIZE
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
       05. DISPLAY VALIDATION ERRORS
    ================================================= */

    function showError(message) {

        fileError.textContent = message;

        fileError.hidden = false;

    }


    /* =================================================
       06. CLEAR VALIDATION ERRORS
    ================================================= */

    function clearError() {

        fileError.textContent = "";

        fileError.hidden = true;

    }


    /* =================================================
       07. RESET SELECTED FILE
    ================================================= */

    function resetFile() {

        fileInput.value = "";

        fileName.textContent = "";

        fileSize.textContent = "";

        selectedFile.hidden = true;

        dropzone.classList.remove("has-file");

        submitButton.disabled = true;

        clearError();

    }


    /* =================================================
       08. VALIDATE EXCEL FILE
    ================================================= */

    function validateFile(file) {

        if (!file) {

            return "Please select an Excel workbook.";

        }

        if (!file.name.toLowerCase().endsWith(".xlsx")) {

            return (
                "Invalid file format. "
                + "Please select an Excel .xlsx workbook."
            );

        }

        if (file.size === 0) {

            return "The selected Excel workbook is empty.";

        }

        return null;

    }


    /* =================================================
       09. DISPLAY SELECTED FILE
    ================================================= */

    function displayFile(file) {

        const error = validateFile(file);

        if (error) {

            resetFile();

            showError(error);

            return;

        }

        clearError();

        fileName.textContent = file.name;

        fileSize.textContent = formatFileSize(file.size);

        selectedFile.hidden = false;

        dropzone.classList.add("has-file");

        submitButton.disabled = false;

    }


    /* =================================================
       10. BROWSE FILE EVENT
    ================================================= */

    fileInput.addEventListener("change", function () {

        if (fileInput.files.length > 0) {

            displayFile(fileInput.files[0]);

        } else {

            resetFile();

        }

    });


    /* =================================================
       11. DRAG AND DROP EVENTS
    ================================================= */

    ["dragenter", "dragover", "dragleave", "drop"]
        .forEach(function (eventName) {

            dropzone.addEventListener(
                eventName,
                function (event) {

                    event.preventDefault();

                    event.stopPropagation();

                }
            );

        });


    /* =================================================
       12. DRAG HIGHLIGHT
    ================================================= */

    dropzone.addEventListener("dragenter", function () {

        dropzone.classList.add("is-dragging");

    });

    dropzone.addEventListener("dragover", function () {

        dropzone.classList.add("is-dragging");

    });

    dropzone.addEventListener("dragleave", function (event) {

        if (!dropzone.contains(event.relatedTarget)) {

            dropzone.classList.remove("is-dragging");

        }

    });


    /* =================================================
       13. HANDLE DROPPED EXCEL WORKBOOK
    ================================================= */

    dropzone.addEventListener("drop", function (event) {

        dropzone.classList.remove("is-dragging");

        if (isSubmitting) {

            return;

        }

        const files = event.dataTransfer.files;

        if (!files.length) {

            return;

        }

        if (files.length > 1) {

            resetFile();

            showError(
                "Please upload only one Excel workbook at a time."
            );

            return;

        }

        const file = files[0];

        const error = validateFile(file);

        if (error) {

            resetFile();

            showError(error);

            return;

        }

        try {

            const transfer = new DataTransfer();

            transfer.items.add(file);

            fileInput.files = transfer.files;

            displayFile(file);

        } catch (error) {

            resetFile();

            showError(
                "Drag and drop is unavailable. "
                + "Please use Browse Files instead."
            );

        }

    });


    /* =================================================
       14. REMOVE SELECTED FILE
    ================================================= */

    removeButton.addEventListener("click", function () {

        if (isSubmitting) {

            return;

        }

        resetFile();

        fileInput.focus();

    });


    /* =================================================
       15. FORM SUBMISSION VALIDATION
    ================================================= */

    form.addEventListener("submit", function (event) {

        if (isSubmitting) {

            event.preventDefault();

            return;

        }

        const file = fileInput.files[0];

        const error = validateFile(file);

        if (error) {

            event.preventDefault();

            showError(error);

            return;

        }


        /* =============================================
           15.1 PREVENT REPEATED SUBMISSIONS
        ============================================= */

        isSubmitting = true;

        submitButton.disabled = true;

        removeButton.disabled = true;

        form.setAttribute("aria-busy", "true");


        /* =============================================
           15.2 DISPLAY IMPORTING INDICATOR
        ============================================= */

        buttonText.textContent = "Importing Students...";

        const buttonIcon = submitButton.querySelector("i");

        if (buttonIcon) {

            buttonIcon.className =
                "fa-solid fa-spinner fa-spin";

        }

    });


    /* =================================================
       16. RESTORE STATE AFTER BROWSER NAVIGATION
    ================================================= */

    window.addEventListener("pageshow", function () {

        isSubmitting = false;

        removeButton.disabled = false;

        form.removeAttribute("aria-busy");

        buttonText.textContent = "Import Students";

        const buttonIcon = submitButton.querySelector("i");

        if (buttonIcon) {

            buttonIcon.className =
                "fa-solid fa-file-import";

        }

        if (fileInput.files.length > 0) {

            displayFile(fileInput.files[0]);

        } else {

            resetFile();

        }

    });

});


/* =====================================================
   END OF IMPORT_STUDENTS.JS

   DATUS INTERNATIONAL SCHOOL
   IB PYP REPORT DELIVERY SYSTEM
===================================================== */
