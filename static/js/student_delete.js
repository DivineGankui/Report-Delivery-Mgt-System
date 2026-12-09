
// =========================================================
// DATUS REPORTCONNECT
// FILE: static/js/student_delete.js
// DESCRIPTION: Student deletion confirmation controls
// =========================================================

(function () {

    "use strict";


    // =====================================================
    // 01. RETRIEVE FORM ELEMENTS
    // =====================================================

    const form = document.getElementById(
        "studentDeleteForm"
    );

    const confirmationInput = document.getElementById(
        "deleteConfirmation"
    );

    const deleteButton = document.getElementById(
        "deleteStudentButton"
    );


    // =====================================================
    // 02. VALIDATE REQUIRED ELEMENTS
    // =====================================================

    if (!form || !confirmationInput || !deleteButton) {
        return;
    }


    // =====================================================
    // 03. INITIAL STATE
    // =====================================================

    const distributionBlocked = confirmationInput.disabled;

    const originalButtonContent = deleteButton.innerHTML;

    let submitting = false;


    // =====================================================
    // 04. VALIDATE CONFIRMATION INPUT
    // =====================================================

    function updateDeleteButton() {

        const confirmed = (
            confirmationInput.value === "DELETE"
        );

        deleteButton.disabled = (
            distributionBlocked ||
            !confirmed ||
            submitting
        );

    }


    // =====================================================
    // 05. MONITOR USER INPUT
    // =====================================================

    confirmationInput.addEventListener(
        "input",
        updateDeleteButton
    );


    // =====================================================
    // 06. HANDLE FORM SUBMISSION
    // =====================================================

    form.addEventListener("submit", function (event) {

        if (
            distributionBlocked ||
            submitting ||
            confirmationInput.value !== "DELETE"
        ) {

            event.preventDefault();

            return;

        }

        submitting = true;

        deleteButton.disabled = true;

        deleteButton.innerHTML = `
            <i class="fa-solid fa-spinner fa-spin"></i>
            <span>Deleting Student...</span>
        `;

    });


    // =====================================================
    // 07. RESTORE BUTTON ON PAGE RETURN
    // =====================================================

    window.addEventListener("pageshow", function () {

        submitting = false;

        deleteButton.innerHTML = originalButtonContent;

        updateDeleteButton();

    });


    // =====================================================
    // 08. INITIALISE CONFIRMATION STATE
    // =====================================================

    updateDeleteButton();

})();
