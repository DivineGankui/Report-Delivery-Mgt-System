
// =========================================================
// DATUS REPORTCONNECT
// IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
//
// FILE: connection.js
// DESCRIPTION: Live application connection monitoring
// =========================================================

(function () {

    "use strict";


    // =====================================================
    // 01. CONNECTION CONFIGURATION
    // =====================================================

    const HEALTH_URL = "/pwa/health/";

    const CHECK_INTERVAL = 30000;

    const REQUEST_TIMEOUT = 5000;

    let checking = false;


    // =====================================================
    // 02. CONNECTION INTERFACE ELEMENTS
    // =====================================================

    const indicator =
        document.getElementById("pwaConnectionStatus");

    const icon =
        document.getElementById("pwaConnectionIcon");

    const text =
        document.getElementById("pwaConnectionText");


    // Stop if the connection indicator is unavailable.

    if (!indicator || !icon || !text) {

        return;

    }


    // =====================================================
    // 03. CONNECTION STATUS CONFIGURATION
    // =====================================================

    const states = {

        online: {

            icon: "fa-solid fa-wifi",
            text: "Online",
            title: "Application server connected"

        },

        offline: {

            icon: "fa-solid fa-wifi",
            text: "Offline",
            title: "Application connection unavailable"

        },

        checking: {

            icon: "fa-solid fa-arrows-rotate",
            text: "Reconnecting",
            title: "Checking application connection"

        }

    };


    // =====================================================
    // 04. UPDATE CONNECTION INTERFACE
    // =====================================================

    function updateStatus(state) {

        const configuration = states[state];

        if (!configuration) {

            return;

        }

        indicator.dataset.state = state;

        indicator.title = configuration.title;

        icon.className = configuration.icon;

        text.textContent = configuration.text;

    }


    // =====================================================
    // 05. APPLICATION SERVER CONNECTION CHECK
    // =====================================================

    async function checkConnection(showChecking = false) {

        if (!navigator.onLine) {

            updateStatus("offline");

            return;

        }

        if (checking) {

            return;

        }

        checking = true;

        if (showChecking) {

            updateStatus("checking");

        }

        const controller = new AbortController();

        const timeout = setTimeout(

            function () {

                controller.abort();

            },

            REQUEST_TIMEOUT

        );

        try {

            const response = await fetch(

                HEALTH_URL,

                {

                    method: "GET",

                    cache: "no-store",

                    credentials: "omit",

                    signal: controller.signal

                }

            );

            if (!response.ok) {

                throw new Error(
                    "Application server unavailable."
                );

            }

            const data = await response.json();

            if (

                data.status !== "online" ||

                data.application !== "Datus ReportConnect"

            ) {

                throw new Error(
                    "Unexpected application response."
                );

            }

            updateStatus(
                navigator.onLine ? "online" : "offline"
            );

        } catch (error) {

            updateStatus("offline");

        } finally {

            clearTimeout(timeout);

            checking = false;

        }

    }


    // =====================================================
    // 06. BROWSER ONLINE EVENT
    // =====================================================

    window.addEventListener(

        "online",

        function () {

            checkConnection(true);

        }

    );


    // =====================================================
    // 07. BROWSER OFFLINE EVENT
    // =====================================================

    window.addEventListener(

        "offline",

        function () {

            updateStatus("offline");

        }

    );


    // =====================================================
    // 08. PERIODIC CONNECTION MONITORING
    // =====================================================

    setInterval(

        function () {

            if (!document.hidden) {

                checkConnection();

            }

        },

        CHECK_INTERVAL

    );


    // =====================================================
    // 09. APPLICATION VISIBILITY CHECK
    // =====================================================

    document.addEventListener(

        "visibilitychange",

        function () {

            if (!document.hidden) {

                checkConnection();

            }

        }

    );


    // =====================================================
    // 10. INITIAL CONNECTION CHECK
    // =====================================================

    checkConnection(true);


})();


// =========================================================
// END OF CONNECTION MONITOR
// =========================================================
