
// =========================================================
// DATUS REPORTCONNECT
// IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
//
// FILE: pwa.js
// DESCRIPTION: PWA registration and installation management
// =========================================================

(function () {

    "use strict";


    // =====================================================
    // 01. PWA VARIABLES
    // =====================================================

    let deferredInstallPrompt = null;

    const installButton =
        document.getElementById("pwaInstallButton");


    // =====================================================
    // 02. DETECT STANDALONE APPLICATION MODE
    // =====================================================

    function isStandalone() {

        return (

            window.matchMedia(
                "(display-mode: standalone)"
            ).matches ||

            window.navigator.standalone === true

        );

    }


    // =====================================================
    // 03. INSTALL BUTTON VISIBILITY
    // =====================================================

    function hideInstallButton() {

        if (installButton) {

            installButton.hidden = true;

        }

    }


    function showInstallButton() {

        if (installButton && !isStandalone()) {

            installButton.hidden = false;

        }

    }


    // =====================================================
    // 04. SERVICE WORKER REGISTRATION
    // =====================================================

    if ("serviceWorker" in navigator) {

        if (window.isSecureContext) {

            navigator.serviceWorker.register(
                "/service-worker.js",
                {
                    scope: "/"
                }
            )

            .then(function (registration) {

                console.info(
                    "[ReportConnect] Service worker registered.",
                    registration.scope
                );

            })

            .catch(function (error) {

                console.error(
                    "[ReportConnect] Service worker registration failed.",
                    error
                );

            });

        } else {

            console.warn(
                "[ReportConnect] A secure context is required."
            );

        }

    } else {

        console.warn(
            "[ReportConnect] Service workers are not supported."
        );

    }


    // =====================================================
    // 05. CAPTURE APPLICATION INSTALLATION PROMPT
    // =====================================================

    window.addEventListener(
        "beforeinstallprompt",

        function (event) {

            // Keep the browser installation prompt available
            // for our custom installation button.

            event.preventDefault();

            deferredInstallPrompt = event;

            showInstallButton();

            console.info(
                "[ReportConnect] Application installation is available."
            );

        }

    );


    // =====================================================
    // 06. HANDLE INSTALL APPLICATION BUTTON
    // =====================================================

    if (installButton) {

        installButton.addEventListener(
            "click",

            async function () {

                if (!deferredInstallPrompt) {

                    return;

                }

                const promptEvent =
                    deferredInstallPrompt;

                deferredInstallPrompt = null;

                hideInstallButton();

                try {

                    await promptEvent.prompt();

                    const choiceResult =
                        await promptEvent.userChoice;

                    if (choiceResult.outcome === "accepted") {

                        console.info(
                            "[ReportConnect] Installation accepted."
                        );

                    } else {

                        console.info(
                            "[ReportConnect] Installation dismissed."
                        );

                    }

                } catch (error) {

                    console.error(
                        "[ReportConnect] Installation prompt failed.",
                        error
                    );

                }

            }

        );

    }


    // =====================================================
    // 07. APPLICATION INSTALLATION COMPLETED
    // =====================================================

    window.addEventListener(
        "appinstalled",

        function () {

            deferredInstallPrompt = null;

            hideInstallButton();

            console.info(
                "[ReportConnect] Application installed successfully."
            );

        }

    );


    // =====================================================
    // 08. INITIAL INSTALLATION STATUS
    // =====================================================

    if (isStandalone()) {

        hideInstallButton();

        console.info(
            "[ReportConnect] Running in standalone application mode."
        );

    }


})();


// =========================================================
// END OF PWA JAVASCRIPT
// =========================================================
