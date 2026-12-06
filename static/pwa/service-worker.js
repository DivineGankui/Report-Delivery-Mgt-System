
// =========================================================
// DATUS REPORTCONNECT
// IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
//
// FILE: service-worker.js
// DESCRIPTION: Secure online-first PWA service worker
// =========================================================


// =========================================================
// 01. SERVICE WORKER INSTALLATION
// =========================================================

self.addEventListener("install", (event) => {

    event.waitUntil(self.skipWaiting());

});


// =========================================================
// 02. SERVICE WORKER ACTIVATION
// =========================================================

self.addEventListener("activate", (event) => {

    event.waitUntil(self.clients.claim());

});


// =========================================================
// 03. NETWORK REQUEST MANAGEMENT
// =========================================================

self.addEventListener("fetch", (event) => {

    // Ignore non-GET requests.
    // Protect form submissions and email distribution.

    if (event.request.method !== "GET") {

        return;

    }

    // Only handle requests to our own application.

    if (
        new URL(event.request.url).origin !==
        self.location.origin
    ) {

        return;

    }

    // Handle page navigation without offline caching.

    if (event.request.mode === "navigate") {

        event.respondWith(

            fetch(event.request, {
                cache: "no-store"
            }).catch(() => {

                return new Response(

                    "Datus ReportConnect is offline. " +
                    "Please check your connection and try again.",

                    {
                        status: 503,
                        headers: {
                            "Content-Type": "text/plain; charset=utf-8",
                            "Cache-Control": "no-store"
                        }
                    }

                );

            })

        );

    }

});


// =========================================================
// END OF SERVICE WORKER
// =========================================================
