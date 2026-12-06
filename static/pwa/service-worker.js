
// =========================================================
// DATUS REPORTCONNECT
// IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
//
// FILE: service-worker.js
// DESCRIPTION: Online-first PWA with branded offline page
// =========================================================


// =========================================================
// 01. CACHE CONFIGURATION
// =========================================================

const CACHE_NAME =
    "datus-reportconnect-offline-v1";

const CACHE_PREFIX =
    "datus-reportconnect-offline-";

const OFFLINE_URL =
    "/static/pwa/offline.html";

const OFFLINE_ICON =
    "/static/pwa/icons/icon-192.png";

const OFFLINE_ASSETS = [

    OFFLINE_URL,
    OFFLINE_ICON

];


// =========================================================
// 02. SERVICE WORKER INSTALLATION
// =========================================================

self.addEventListener("install", (event) => {

    event.waitUntil(

        (async () => {

            const cache =
                await caches.open(CACHE_NAME);

            await cache.addAll(

                OFFLINE_ASSETS.map((url) => {

                    return new Request(url, {

                        cache: "reload",
                        credentials: "omit"

                    });

                })

            );

            await self.skipWaiting();

        })()

    );

});


// =========================================================
// 03. SERVICE WORKER ACTIVATION
// =========================================================

self.addEventListener("activate", (event) => {

    event.waitUntil(

        (async () => {

            const cacheNames =
                await caches.keys();

            await Promise.all(

                cacheNames

                    .filter((name) => {

                        return (

                            name.startsWith(CACHE_PREFIX) &&

                            name !== CACHE_NAME

                        );

                    })

                    .map((name) => {

                        return caches.delete(name);

                    })

            );

            await self.clients.claim();

        })()

    );

});


// =========================================================
// 04. NETWORK REQUEST MANAGEMENT
// =========================================================

self.addEventListener("fetch", (event) => {

    const request = event.request;

    const url = new URL(request.url);


    // -----------------------------------------------------
    // 04.1 IGNORE NON-GET REQUESTS
    // -----------------------------------------------------

    if (request.method !== "GET") {

        return;

    }


    // -----------------------------------------------------
    // 04.2 IGNORE EXTERNAL REQUESTS
    // -----------------------------------------------------

    if (url.origin !== self.location.origin) {

        return;

    }


    // -----------------------------------------------------
    // 04.3 HANDLE APPROVED OFFLINE ASSETS
    // -----------------------------------------------------

    if (

        OFFLINE_ASSETS.includes(url.pathname) &&

        !url.search

    ) {

        event.respondWith(

            (async () => {

                const cache =
                    await caches.open(CACHE_NAME);

                const cachedResponse =
                    await cache.match(url.pathname);

                return cachedResponse ||

                    fetch(request);

            })()

        );

        return;

    }


    // -----------------------------------------------------
    // 04.4 PROTECT REPORT AND MEDIA REQUESTS
    // -----------------------------------------------------

    if (

        url.pathname.startsWith("/media/") ||

        url.pathname.toLowerCase().endsWith(".pdf")

    ) {

        event.respondWith(

            fetch(request, {

                cache: "no-store"

            })

        );

        return;

    }


    // -----------------------------------------------------
    // 04.5 ONLINE-FIRST PAGE NAVIGATION
    // -----------------------------------------------------

    if (request.mode === "navigate") {

        event.respondWith(

            (async () => {

                try {

                    return await fetch(request, {

                        cache: "no-store"

                    });

                } catch (error) {

                    const cache =
                        await caches.open(CACHE_NAME);

                    const offlineResponse =
                        await cache.match(OFFLINE_URL);

                    if (offlineResponse) {

                        return new Response(

                            await offlineResponse.text(),

                            {

                                status: 503,

                                headers: {

                                    "Content-Type":
                                        "text/html; charset=utf-8",

                                    "Cache-Control":
                                        "no-store"

                                }

                            }

                        );

                    }


                    // Emergency fallback if the branded
                    // offline page is unavailable.

                    return new Response(

                        "Datus ReportConnect is offline. " +
                        "Please check your connection.",

                        {

                            status: 503,

                            headers: {

                                "Content-Type":
                                    "text/plain; charset=utf-8",

                                "Cache-Control":
                                    "no-store"

                            }

                        }

                    );

                }

            })()

        );

    }

});


// =========================================================
// END OF SERVICE WORKER
// =========================================================
