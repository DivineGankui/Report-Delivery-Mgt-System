/* =========================================================
   DATUS REPORTCONNECT
   DATUS INTERNATIONAL SCHOOL

   FILE: notifications.js
   DESCRIPTION: Notification Management System
   VERSION: 2.0
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    "use strict";


    /* =====================================================
       01. NOTIFICATION WRAPPER
    ===================================================== */

    const wrapper = document.getElementById(
        "notificationWrapper"
    );

    if (!wrapper) return;


    /* =====================================================
       02. ELEMENT REFERENCES
    ===================================================== */

    const getElement = (id) => document.getElementById(id);

    const toggle = getElement("notificationToggle");
    const panel = getElement("notificationPanel");
    const badge = getElement("notificationBadge");
    const bellIcon = getElement("notificationBellIcon");

    const closeButton = getElement("notificationClose");
    const markAllButton = getElement("notificationMarkAll");

    const notificationList = getElement("notificationList");

    const loadingState = getElement("notificationLoading");
    const emptyState = getElement("notificationEmpty");
    const emptyTitle = getElement("notificationEmptyTitle");
    const emptyMessage = getElement("notificationEmptyMessage");

    const errorState = getElement("notificationError");
    const retryButton = getElement("notificationRetry");

    const subtitle = getElement("notificationSubtitle");
    const announcement = getElement("notificationAnnouncement");

    const unreadFilterCount = getElement(
        "notificationUnreadFilterCount"
    );

    const soundToggle = getElement("notificationSoundToggle");
    const soundIcon = getElement("notificationSoundIcon");

    const loadMoreButton = getElement("notificationLoadMore");

    const loadMoreWrapper = getElement(
        "notificationLoadMoreWrapper"
    );

    const connectionStatus = getElement(
        "notificationConnectionStatus"
    );

    const filterButtons = wrapper.querySelectorAll(
        "[data-notification-filter]"
    );

    if (!toggle || !panel || !badge || !notificationList) {
        return;
    }


    /* =====================================================
       03. API ENDPOINTS
    ===================================================== */

    const endpoints = {

        feed: wrapper.dataset.feedUrl,

        count: wrapper.dataset.countUrl,

        markAll: wrapper.dataset.markAllUrl,

        read: wrapper.dataset.readUrl,

        unread: wrapper.dataset.unreadUrl,

        dashboard: wrapper.dataset.centreUrl

    };


    /* =====================================================
       04. SYSTEM CONFIGURATION
    ===================================================== */

    const CONFIG = {

        pollingInterval: 30000,

        requestTimeout: 15000,

        animationDuration: 950,

        maximumBadgeCount: 99,

        soundStorageKey: "datus-notification-sound",

        soundVolume: 0.10

    };


    /* =====================================================
       05. APPLICATION STATE
    ===================================================== */

    let notifications = [];

    let unreadCount = 0;

    let activeFilter = "all";

    let hasLoaded = false;

    let requestLoading = false;

    let mutationLoading = false;

    let sessionExpired = false;

    let pollingTimer = null;

    let animationTimer = null;

    let latestNotificationId = null;

    let nextCursor = null;

    let hasMore = false;

    let soundEnabled = false;

    let audioContext = null;

    let requestVersion = 0;


    /* =====================================================
       06. CATEGORY ICONS
    ===================================================== */

    const categoryIcons = {

        student: "fa-solid fa-user-graduate",

        report: "fa-solid fa-file-pdf",

        email: "fa-solid fa-envelope",

        user: "fa-solid fa-users",

        academic: "fa-solid fa-calendar-days",

        security: "fa-solid fa-shield-halved",

        system: "fa-solid fa-gear"

    };


    /* =====================================================
       07. SEVERITY ICONS
    ===================================================== */

    const severityIcons = {

        success: "fa-solid fa-circle-check",

        warning: "fa-solid fa-triangle-exclamation",

        error: "fa-solid fa-circle-exclamation"

    };


    /* =====================================================
       08. CSRF PROTECTION
    ===================================================== */

    function getCsrfToken() {

        const input = document.querySelector(
            "#notificationCsrfForm " +
            "input[name='csrfmiddlewaretoken']"
        );

        return input ? input.value : "";

    }


    /* =====================================================
       09. SAFE INTERNAL URL
    ===================================================== */

    function getSafeUrl(value) {

        if (!value) return null;

        try {

            const url = new URL(
                value,
                window.location.origin
            );

            if (
                url.origin !== window.location.origin ||
                !["http:", "https:"].includes(url.protocol)
            ) {
                return null;
            }

            return url.href;

        } catch (error) {

            return null;

        }

    }


    /* =====================================================
       10. INDIVIDUAL NOTIFICATION URL
    ===================================================== */

    function getNotificationUrl(template, id) {

        const notificationId = String(id);

        if (!/^[1-9]\d*$/.test(notificationId)) {

            throw new Error("Invalid notification ID.");

        }

        if (!template || !template.includes("/0/")) {

            throw new Error(
                "Notification endpoint unavailable."
            );

        }

        return template.replace(
            "/0/",
            "/" + notificationId + "/"
        );

    }


    /* =====================================================
       11. CONNECTION STATUS
    ===================================================== */

    function updateConnectionStatus(state, message) {

        if (!connectionStatus) return;

        connectionStatus.textContent = message;

        const container = connectionStatus.closest(
            ".notification-footer-status"
        );

        if (container) {

            container.dataset.state = state;

        }

    }


    /* =====================================================
       12. SECURE API REQUESTS
    ===================================================== */

    async function apiRequest(url, method = "GET") {

        if (!url) {

            throw new Error(
                "Notification endpoint unavailable."
            );

        }

        const target = new URL(
            url,
            window.location.origin
        );

        if (target.origin !== window.location.origin) {

            throw new Error("Invalid API destination.");

        }

        const controller = new AbortController();

        const timeout = window.setTimeout(
            () => controller.abort(),
            CONFIG.requestTimeout
        );

        const headers = {

            "Accept": "application/json",

            "X-Requested-With": "XMLHttpRequest"

        };

        try {

            if (method === "POST") {

                const csrfToken = getCsrfToken();

                if (!csrfToken) {

                    throw new Error(
                        "Security token unavailable."
                    );

                }

                headers["X-CSRFToken"] = csrfToken;

            }

            const response = await fetch(target.href, {

                method: method,

                credentials: "same-origin",

                cache: "no-store",

                headers: headers,

                signal: controller.signal

            });

            const contentType =
                response.headers.get("content-type") || "";

            if (
                response.status === 401 ||
                (
                    response.redirected &&
                    !contentType.includes("application/json")
                )
            ) {

                sessionExpired = true;

                stopPolling();

                notifications = [];

                notificationList.replaceChildren();

                updateUnreadCount(0);

                updateConnectionStatus(
                    "offline",
                    "Session expired"
                );

                throw new Error(
                    "Your session has expired."
                );

            }

            if (!response.ok) {

                throw new Error(
                    "Request failed: " + response.status
                );

            }

            if (!contentType.includes("application/json")) {

                throw new Error(
                    "Unexpected server response."
                );

            }

            const data = await response.json();

            if (data.success !== true) {

                throw new Error(
                    "Notification request unsuccessful."
                );

            }

            updateConnectionStatus(
                "online",
                "Automatic updates enabled"
            );

            return data;

        } finally {

            window.clearTimeout(timeout);

        }

    }


    /* =====================================================
       13. ACCESSIBILITY ANNOUNCEMENTS
    ===================================================== */

    function announce(message) {

        if (announcement) {

            announcement.textContent = message;

        }

    }


    /* =====================================================
       14. SOUND PREFERENCE STORAGE
    ===================================================== */

    function loadSoundPreference() {

        try {

            return localStorage.getItem(
                CONFIG.soundStorageKey
            ) === "enabled";

        } catch (error) {

            return false;

        }

    }

    function saveSoundPreference() {

        try {

            localStorage.setItem(

                CONFIG.soundStorageKey,

                soundEnabled ? "enabled" : "muted"

            );

        } catch (error) {

            // Sound remains available for this page.

        }

    }


    /* =====================================================
       15. INITIALIZE AUDIO ENGINE
    ===================================================== */

    async function initializeAudio() {

        try {

            const AudioEngine =

                window.AudioContext ||
                window.webkitAudioContext;

            if (!AudioEngine) return false;

            if (!audioContext) {

                audioContext = new AudioEngine();

            }

            if (audioContext.state === "suspended") {

                await audioContext.resume();

            }

            return audioContext.state === "running";

        } catch (error) {

            return false;

        }

    }


    /* =====================================================
       16. PLAY PROFESSIONAL NOTIFICATION CHIME
    ===================================================== */

    function playNotificationSound() {

        if (
            !soundEnabled ||
            !audioContext ||
            audioContext.state !== "running" ||
            document.hidden
        ) {

            return;

        }

        try {

            const startTime =
                audioContext.currentTime;

            const notes = [

                {
                    frequency: 659.25,
                    delay: 0,
                    duration: 0.20
                },

                {
                    frequency: 880,
                    delay: 0.15,
                    duration: 0.35
                }

            ];

            notes.forEach(function (note) {

                const oscillator =
                    audioContext.createOscillator();

                const gain =
                    audioContext.createGain();

                const start =
                    startTime + note.delay;

                const end =
                    start + note.duration;

                oscillator.type = "sine";

                oscillator.frequency.setValueAtTime(
                    note.frequency,
                    start
                );

                gain.gain.setValueAtTime(
                    0.001,
                    start
                );

                gain.gain.exponentialRampToValueAtTime(
                    CONFIG.soundVolume,
                    start + 0.025
                );

                gain.gain.exponentialRampToValueAtTime(
                    0.001,
                    end
                );

                oscillator.connect(gain);

                gain.connect(
                    audioContext.destination
                );

                oscillator.start(start);

                oscillator.stop(end + 0.02);

                oscillator.onended = function () {

                    oscillator.disconnect();

                    gain.disconnect();

                };

            });

        } catch (error) {

            console.warn(
                "Notification sound unavailable."
            );

        }

    }


    /* =====================================================
       17. UPDATE SOUND CONTROL
    ===================================================== */

    function updateSoundControl() {

        if (!soundToggle) return;

        const supported = Boolean(

            window.AudioContext ||
            window.webkitAudioContext

        );

        const audioReady = Boolean(

            audioContext &&
            audioContext.state === "running"

        );

        soundToggle.disabled = !supported;

        soundToggle.setAttribute(
            "aria-pressed",
            String(soundEnabled)
        );

        let label = "Enable notification sound";

        if (soundEnabled) {

            label = audioReady

                ? "Mute notification sound"

                : "Sound enabled; interaction required";

        }

        if (!supported) {

            label = "Notification audio unsupported";

        }

        soundToggle.title = label;

        soundToggle.setAttribute(
            "aria-label",
            label
        );

        if (soundIcon) {

            soundIcon.className = soundEnabled

                ? "fa-solid fa-volume-high"

                : "fa-solid fa-volume-xmark";

        }

    }


    /* =====================================================
       18. ENABLE OR MUTE NOTIFICATION SOUND
    ===================================================== */

    async function toggleNotificationSound() {

        if (soundEnabled) {

            soundEnabled = false;

            saveSoundPreference();

            updateSoundControl();

            announce("Notification sound muted.");

            return;

        }

        soundEnabled = true;

        const ready = await initializeAudio();

        saveSoundPreference();

        updateSoundControl();

        if (ready) {

            playNotificationSound();

            announce("Notification sound enabled.");

        } else {

            announce(
                "Sound enabled. Browser audio is not ready."
            );

        }

    }


    /* =====================================================
       19. UNLOCK BROWSER AUDIO
    ===================================================== */

    async function unlockAudio() {

        if (!soundEnabled) return;

        if (
            audioContext &&
            audioContext.state === "running"
        ) {

            return;

        }

        await initializeAudio();

        updateSoundControl();

    }

    document.addEventListener(
        "pointerdown",
        unlockAudio
    );

    document.addEventListener(
        "keydown",
        unlockAudio
    );


    /* =====================================================
       20. ANIMATE NOTIFICATION BELL
    ===================================================== */

    function animateBell() {

        if (
            window.matchMedia(
                "(prefers-reduced-motion: reduce)"
            ).matches
        ) {

            return;

        }

        window.clearTimeout(animationTimer);

        wrapper.classList.remove(
            "notification-ring"
        );

        void wrapper.offsetWidth;

        wrapper.classList.add(
            "notification-ring"
        );

        animationTimer = window.setTimeout(

            function () {

                wrapper.classList.remove(
                    "notification-ring"
                );

            },

            CONFIG.animationDuration

        );

    }


    /* =====================================================
       21. NEW NOTIFICATION ALERT
    ===================================================== */

    function detectNewNotifications(items, serverLatestId) {

        let newestId = Number(serverLatestId) || 0;

        items.forEach(function (item) {

            const id = Number(item.id);

            if (Number.isSafeInteger(id)) {

                newestId = Math.max(
                    newestId,
                    id
                );

            }

        });

        // Establish a baseline without ringing for
        // notifications already present at page load.

        if (latestNotificationId === null) {

            latestNotificationId = newestId;

            return;

        }

        if (newestId > latestNotificationId) {

            latestNotificationId = newestId;

            animateBell();

            playNotificationSound();

            announce(
                "New notification received."
            );

        }

    }


    /* =====================================================
       22. UPDATE UNREAD COUNTER
    ===================================================== */

    function updateUnreadCount(value) {

        const count = Number(value);

        unreadCount = Number.isFinite(count)

            ? Math.max(0, Math.floor(count))

            : 0;

        const displayedCount =

            unreadCount > CONFIG.maximumBadgeCount

                ? "99+"

                : String(unreadCount);

        badge.textContent = displayedCount;

        badge.hidden = unreadCount === 0;

        wrapper.classList.toggle(
            "has-unread",
            unreadCount > 0
        );

        if (bellIcon) {

            bellIcon.className = unreadCount > 0

                ? "fa-solid fa-bell"

                : "fa-regular fa-bell";

        }

        if (unreadFilterCount) {

            unreadFilterCount.textContent =
                displayedCount;

            unreadFilterCount.hidden =
                unreadCount === 0;

        }

        if (subtitle) {

            subtitle.textContent = unreadCount > 0

                ? "You have " +
                  unreadCount +
                  " unread notification" +
                  (unreadCount === 1 ? "" : "s")

                : "You're all caught up";

        }

        const label =

            "Notifications, " +
            unreadCount +
            " unread";

        toggle.setAttribute(
            "aria-label",
            label
        );

        toggle.title = label;

        updateActionButtons();

    }


    /* =====================================================
       23. FORMAT NOTIFICATION TIME
    ===================================================== */

    function formatNotificationTime(value) {

        const date = new Date(value);

        if (Number.isNaN(date.getTime())) {

            return "";

        }

        const seconds = Math.max(

            0,

            Math.floor(
                (Date.now() - date.getTime()) / 1000
            )

        );

        const minutes = Math.floor(seconds / 60);

        const hours = Math.floor(minutes / 60);

        const days = Math.floor(hours / 24);

        if (seconds < 60) {

            return "Just now";

        }

        if (minutes < 60) {

            return minutes +

                (minutes === 1

                    ? " minute ago"

                    : " minutes ago");

        }

        if (hours < 24) {

            return hours +

                (hours === 1

                    ? " hour ago"

                    : " hours ago");

        }

        if (days < 7) {

            return days +

                (days === 1

                    ? " day ago"

                    : " days ago");

        }

        return date.toLocaleDateString("en-GB", {

            day: "numeric",

            month: "short",

            year: "numeric"

        });

    }


    /* =====================================================
       24. SAFE HTML ELEMENT CREATION
    ===================================================== */

    function createElement(tag, className, text) {

        const element =
            document.createElement(tag);

        if (className) {

            element.className = className;

        }

        if (text !== undefined) {

            element.textContent = String(text);

        }

        return element;

    }


    /* =====================================================
       25. CREATE INDIVIDUAL NOTIFICATION
    ===================================================== */

    function createNotificationItem(notification) {

        const rawCategory = String(

            notification.category || "system"

        ).toLowerCase();

        const category =

            Object.prototype.hasOwnProperty.call(
                categoryIcons,
                rawCategory
            )

                ? rawCategory

                : "system";

        const rawLevel = String(

            notification.level || "info"

        ).toLowerCase();

        const level = [

            "info",
            "success",
            "warning",
            "error"

        ].includes(rawLevel)

            ? rawLevel

            : "info";


        /* NOTIFICATION ITEM */

        const item = createElement(

            "button",

            "notification-item"

        );

        item.type = "button";

        item.dataset.notificationId =
            notification.id;

        item.disabled =
            mutationLoading || sessionExpired;

        item.classList.toggle(

            "is-unread",

            !notification.is_read

        );

        item.setAttribute(

            "aria-label",

            (notification.is_read

                ? "Read: "

                : "Unread: ") +

            (notification.title || "Notification")

        );


        /* CATEGORY ICON */

        const iconContainer = createElement(

            "span",

            "notification-icon " +

            "category-" + category + " " +

            "level-" + level

        );

        const icon = createElement(

            "i",

            severityIcons[level] ||
            categoryIcons[category]

        );

        icon.setAttribute(
            "aria-hidden",
            "true"
        );

        iconContainer.appendChild(icon);


        /* NOTIFICATION CONTENT */

        const content = createElement(

            "span",

            "notification-content"

        );

        const title = createElement(

            "strong",

            "notification-title",

            notification.title || "Notification"

        );

        const message = createElement(

            "span",

            "notification-message",

            notification.message || ""

        );


        /* METADATA */

        const meta = createElement(

            "span",

            "notification-meta"

        );

        const time = createElement(

            "span",

            "notification-time"

        );

        const clockIcon = createElement(

            "i",

            "fa-regular fa-clock"

        );

        clockIcon.setAttribute(
            "aria-hidden",
            "true"
        );

        time.append(

            clockIcon,

            createElement(

                "span",

                "",

                formatNotificationTime(
                    notification.created_at
                )

            )

        );


        /* CATEGORY LABEL */

        const categoryLabel = createElement(

            "span",

            "notification-category",

            notification.category_display || "System"

        );


        /* READ OR UNREAD LABEL */

        const readStatus = createElement(

            "span",

            "notification-read-status"

        );

        const statusIcon = createElement(

            "i",

            notification.is_read

                ? "fa-solid fa-check-double"

                : "fa-solid fa-circle"

        );

        statusIcon.setAttribute(
            "aria-hidden",
            "true"
        );

        readStatus.append(

            statusIcon,

            createElement(

                "span",

                "",

                notification.is_read

                    ? "Read"

                    : "Unread"

            )

        );

        meta.append(

            time,

            categoryLabel,

            readStatus

        );

        content.append(

            title,

            message,

            meta

        );


        /* UNREAD STATUS DOT */

        const unreadDot = createElement(

            "span",

            "notification-unread-dot"

        );

        unreadDot.setAttribute(
            "aria-hidden",
            "true"
        );

        item.append(

            iconContainer,

            content,

            unreadDot

        );


        /* MARK AS READ WHEN CLICKED */

        item.addEventListener(

            "click",

            function () {

                openNotification(notification);

            }

        );

        return item;

    }


    /* =====================================================
       26. ALL, READ AND UNREAD FILTERS
    ===================================================== */

    function getVisibleNotifications() {

        if (activeFilter === "unread") {

            return notifications.filter(

                notification => !notification.is_read

            );

        }

        if (activeFilter === "read") {

            return notifications.filter(

                notification => notification.is_read

            );

        }

        return notifications;

    }

    function updateFilterButtons() {

        filterButtons.forEach(function (button) {

            const isActive =

                button.dataset.notificationFilter ===
                activeFilter;

            button.classList.toggle(
                "active",
                isActive
            );

            button.setAttribute(
                "aria-pressed",
                String(isActive)
            );

        });

    }


    /* =====================================================
       27. UPDATE ACTION BUTTONS
    ===================================================== */

    function updateActionButtons() {

        if (markAllButton) {

            markAllButton.disabled =

                unreadCount === 0 ||
                mutationLoading ||
                sessionExpired;

        }

        if (loadMoreButton) {

            loadMoreButton.disabled =

                requestLoading ||
                mutationLoading ||
                sessionExpired;

        }

        if (loadMoreWrapper) {

            loadMoreWrapper.hidden = !hasMore;

        }

        notificationList.querySelectorAll(

            ".notification-item"

        ).forEach(function (item) {

            item.disabled =
                mutationLoading || sessionExpired;

        });

    }


    /* =====================================================
       28. EMPTY NOTIFICATION STATE
    ===================================================== */

    function showEmptyState() {

        if (!emptyState) return;

        let title = "No notifications yet";

        let message =

            "New system notifications will appear here.";

        if (activeFilter === "unread") {

            title = "You're all caught up!";

            message = "You have no unread notifications.";

            if (unreadCount > 0) {

                title = "No unread notifications in this list";

                message = hasMore

                    ? "Load older notifications to see more."

                    : "Older unread notifications may exist.";

            }

        }

        if (activeFilter === "read") {

            title = "No read notifications";

            message = hasMore

                ? "Load older notifications to see more."

                : "Read notifications will appear here.";

        }

        if (emptyTitle) {

            emptyTitle.textContent = title;

        }

        if (emptyMessage) {

            emptyMessage.textContent = message;

        }

        emptyState.hidden = false;

    }


    /* =====================================================
       29. RENDER NOTIFICATION LIST
    ===================================================== */

    function renderNotifications() {

        const focusedId =

            document.activeElement?.dataset
                ?.notificationId;

        const previousScroll =
            notificationList.scrollTop;

        notificationList.replaceChildren();

        if (loadingState) loadingState.hidden = true;

        if (emptyState) emptyState.hidden = true;

        if (errorState) errorState.hidden = true;

        const visibleNotifications =
            getVisibleNotifications();

        if (!visibleNotifications.length) {

            notificationList.hidden = true;

            showEmptyState();

            updateActionButtons();

            return;

        }

        const fragment =
            document.createDocumentFragment();

        visibleNotifications.forEach(

            function (notification) {

                fragment.appendChild(

                    createNotificationItem(notification)

                );

            }

        );

        notificationList.appendChild(fragment);

        notificationList.hidden = false;

        notificationList.scrollTop = previousScroll;

        if (focusedId) {

            const items = Array.from(

                notificationList.querySelectorAll(
                    "[data-notification-id]"
                )

            );

            const matchingItem = items.find(

                item =>

                    item.dataset.notificationId ===
                    focusedId

            );

            matchingItem?.focus({

                preventScroll: true

            });

        }

        updateActionButtons();

    }


    /* =====================================================
       30. LOADING STATE
    ===================================================== */

    function showLoadingState() {

        notificationList.hidden = true;

        if (emptyState) emptyState.hidden = true;

        if (errorState) errorState.hidden = true;

        if (loadingState) loadingState.hidden = false;

    }


    /* =====================================================
       31. ERROR STATE
    ===================================================== */

    function showErrorState(error) {

        if (loadingState) loadingState.hidden = true;

        if (emptyState) emptyState.hidden = true;

        notificationList.hidden = true;

        if (errorState) {

            errorState.hidden = false;

            const message = errorState.querySelector(
                "small"
            );

            if (message) {

                message.textContent = sessionExpired

                    ? "Your session has expired. Sign in again."

                    : "Please check your connection and try again.";

            }

        }

        if (retryButton) {

            retryButton.disabled = sessionExpired;

        }

        updateConnectionStatus(

            "offline",

            sessionExpired

                ? "Session expired"

                : "Connection unavailable"

        );

        announce(

            sessionExpired

                ? "Your session has expired."

                : "Unable to load notifications."

        );

        console.warn(

            "Notification request failed:",

            error?.message || "Unknown error"

        );

    }


    /* =====================================================
       32. MERGE NOTIFICATIONS WITHOUT DUPLICATES
    ===================================================== */

    function mergeNotifications(existing, incoming) {

        const records = new Map();

        existing.forEach(function (item) {

            records.set(
                String(item.id),
                item
            );

        });

        incoming.forEach(function (item) {

            records.set(
                String(item.id),
                item
            );

        });

        return Array.from(records.values()).sort(

            function (a, b) {

                const timeDifference =

                    new Date(b.created_at).getTime() -

                    new Date(a.created_at).getTime();

                return timeDifference ||

                    Number(b.id) - Number(a.id);

            }

        );

    }


    /* =====================================================
       33. FETCH NOTIFICATIONS
    ===================================================== */

    async function loadNotifications(

        showLoading = true,

        append = false

    ) {

        if (
            requestLoading ||
            mutationLoading ||
            sessionExpired
        ) {

            return;

        }

        if (append && (!hasMore || !nextCursor)) {

            return;

        }

        requestLoading = true;

        const version = ++requestVersion;

        updateActionButtons();

        if (showLoading && !hasLoaded) {

            showLoadingState();

        }

        try {

            const url = new URL(

                endpoints.feed,

                window.location.origin

            );

            if (append) {

                url.searchParams.set(
                    "cursor",
                    nextCursor
                );

            }

            const data = await apiRequest(url.href);

            if (version !== requestVersion) {

                return;

            }

            const incoming = Array.isArray(
                data.notifications
            )

                ? data.notifications

                : [];

            if (!append) {

                detectNewNotifications(

                    incoming,

                    data.latest_notification_id

                );

            }

            notifications = append

                ? mergeNotifications(
                    notifications,
                    incoming
                )

                : incoming;

            nextCursor = data.next_cursor || null;

            hasMore = Boolean(

                data.has_more && nextCursor

            );

            hasLoaded = true;

            updateUnreadCount(
                data.unread_count
            );

            if (!panel.hidden) {

                renderNotifications();

            }

        } catch (error) {

            if (version === requestVersion) {

                if (!panel.hidden) {

                    showErrorState(error);

                } else {

                    updateConnectionStatus(
                        "offline",
                        "Connection unavailable"
                    );

                }

            }

        } finally {

            requestLoading = false;

            updateActionButtons();

        }

    }


    /* =====================================================
       34. LOAD OLDER NOTIFICATIONS
    ===================================================== */

    function loadOlderNotifications() {

        loadNotifications(false, true);

    }


    /* =====================================================
       35. OPEN AND CLOSE DROPDOWN
    ===================================================== */

    function openPanel() {

        panel.hidden = false;

        toggle.setAttribute(
            "aria-expanded",
            "true"
        );

        activeFilter = "all";

        updateFilterButtons();

        if (sessionExpired) {

            showErrorState(
                new Error("Session expired.")
            );

            return;

        }

        if (hasLoaded) {

            renderNotifications();

        } else {

            showLoadingState();

        }

        loadNotifications(true);

    }

    function closePanel(restoreFocus = false) {

        panel.hidden = true;

        toggle.setAttribute(
            "aria-expanded",
            "false"
        );

        if (restoreFocus) {

            toggle.focus();

        }

    }

    function togglePanel() {

        if (panel.hidden) {

            openPanel();

        } else {

            closePanel();

        }

    }


    /* =====================================================
       36. MUTATION CONTROL
    ===================================================== */

    function setMutationLoading(value) {

        mutationLoading = value;

        if (value) {

            requestVersion += 1;

        }

        panel.setAttribute(

            "aria-busy",

            String(value)

        );

        updateActionButtons();

    }


    /* =====================================================
       37. MARK INDIVIDUAL NOTIFICATION AS READ
    ===================================================== */

    async function openNotification(notification) {

        if (
            mutationLoading ||
            sessionExpired
        ) {

            return;

        }

        if (notification.is_read) {

            return;

        }

        setMutationLoading(true);

        try {

            const url = getNotificationUrl(

                endpoints.read,

                notification.id

            );

            const data = await apiRequest(

                url,

                "POST"

            );

            notifications = notifications.map(

                function (item) {

                    if (

                        String(item.id) ===
                        String(notification.id)

                    ) {

                        return {

                            ...item,

                            is_read: true,

                            read_at: new Date().toISOString()

                        };

                    }

                    return item;

                }

            );

            updateUnreadCount(
                data.unread_count
            );

            renderNotifications();

            announce(
                "Notification marked as read."
            );

        } catch (error) {

            showErrorState(error);

        } finally {

            setMutationLoading(false);

        }

    }


    /* =====================================================
       38. MARK ALL NOTIFICATIONS AS READ
    ===================================================== */

    async function markAllNotificationsRead() {

        if (
            mutationLoading ||
            unreadCount === 0 ||
            sessionExpired
        ) {

            return;

        }

        setMutationLoading(true);

        try {

            const data = await apiRequest(

                endpoints.markAll,

                "POST"

            );

            notifications = notifications.map(

                function (notification) {

                    return {

                        ...notification,

                        is_read: true

                    };

                }

            );

            updateUnreadCount(
                data.unread_count
            );

            renderNotifications();

            announce(
                "All notifications marked as read."
            );

        } catch (error) {

            showErrorState(error);

        } finally {

            setMutationLoading(false);

        }

    }


    /* =====================================================
       39. FILTER EVENTS
    ===================================================== */

    filterButtons.forEach(function (button) {

        button.addEventListener(

            "click",

            function () {

                if (
                    mutationLoading ||
                    sessionExpired
                ) {

                    return;

                }

                const filter =
                    button.dataset.notificationFilter;

                activeFilter = [

                    "all",
                    "unread",
                    "read"

                ].includes(filter)

                    ? filter

                    : "all";

                updateFilterButtons();

                if (hasLoaded) {

                    notificationList.scrollTop = 0;

                    renderNotifications();

                } else {

                    loadNotifications(true);

                }

            }

        );

    });


    /* =====================================================
       40. BUTTON EVENTS
    ===================================================== */

    toggle.addEventListener(

        "click",

        togglePanel

    );

    closeButton?.addEventListener(

        "click",

        () => closePanel(true)

    );

    markAllButton?.addEventListener(

        "click",

        markAllNotificationsRead

    );

    soundToggle?.addEventListener(

        "click",

        toggleNotificationSound

    );

    loadMoreButton?.addEventListener(

        "click",

        loadOlderNotifications

    );

    retryButton?.addEventListener(

        "click",

        function () {

            hasLoaded = false;

            loadNotifications(true);

        }

    );


    /* =====================================================
       41. CLICK OUTSIDE TO CLOSE
    ===================================================== */

    document.addEventListener(

        "click",

        function (event) {

            if (

                !panel.hidden &&

                !wrapper.contains(event.target)

            ) {

                closePanel();

            }

        }

    );


    /* =====================================================
       42. KEYBOARD ACCESSIBILITY
    ===================================================== */

    document.addEventListener(

        "keydown",

        function (event) {

            if (

                event.key === "Escape" &&

                !panel.hidden

            ) {

                closePanel(true);

            }

        }

    );


    /* =====================================================
       43. AUTOMATIC NOTIFICATION POLLING
    ===================================================== */

    async function pollNotifications() {

        if (

            document.hidden ||

            !navigator.onLine ||

            mutationLoading ||

            sessionExpired

        ) {

            return;

        }

        // Fetch recent notifications instead of only
        // checking whether the unread count increased.

        // Preserve older records while the user
        // is browsing the expanded history.

        if (!panel.hidden && notifications.length > 10) {

            try {

                if (
                    requestLoading ||
                    mutationLoading
                ) return;

                requestLoading = true;

                const version = ++requestVersion;

                const data = await apiRequest(
                    endpoints.feed
                );

                if (version !== requestVersion) {

                    return;

                }

                const incoming = Array.isArray(
                    data.notifications
                )

                    ? data.notifications

                    : [];

                detectNewNotifications(

                    incoming,

                    data.latest_notification_id

                );

                notifications = mergeNotifications(

                    notifications,

                    incoming

                );

                updateUnreadCount(
                    data.unread_count
                );

                renderNotifications();

            } catch (error) {

                showErrorState(error);

            } finally {

                requestLoading = false;

                updateActionButtons();

            }

            return;

        }

        await loadNotifications(false);

    }


    /* =====================================================
       44. START AUTOMATIC POLLING
    ===================================================== */

    function startPolling() {

        if (

            pollingTimer !== null ||

            sessionExpired ||

            document.hidden ||

            !navigator.onLine

        ) {

            return;

        }

        pollingTimer = window.setInterval(

            pollNotifications,

            CONFIG.pollingInterval

        );

    }


    /* =====================================================
       45. STOP AUTOMATIC POLLING
    ===================================================== */

    function stopPolling() {

        if (pollingTimer !== null) {

            window.clearInterval(
                pollingTimer
            );

            pollingTimer = null;

        }

    }


    /* =====================================================
       46. PAGE VISIBILITY MANAGEMENT
    ===================================================== */

    document.addEventListener(

        "visibilitychange",

        function () {

            if (document.hidden) {

                stopPolling();

            } else {

                pollNotifications();

                startPolling();

            }

        }

    );


    /* =====================================================
       47. INTERNET CONNECTION MANAGEMENT
    ===================================================== */

    window.addEventListener(

        "online",

        function () {

            updateConnectionStatus(

                "checking",

                "Reconnecting..."

            );

            pollNotifications();

            startPolling();

        }

    );

    window.addEventListener(

        "offline",

        function () {

            stopPolling();

            updateConnectionStatus(

                "offline",

                "You are offline"

            );

            announce(
                "Internet connection unavailable."
            );

        }

    );


    /* =====================================================
       48. SOUND PREFERENCE SYNCHRONIZATION
    ===================================================== */

    window.addEventListener(

        "storage",

        function (event) {

            if (
                event.key === CONFIG.soundStorageKey
            ) {

                soundEnabled = loadSoundPreference();

                updateSoundControl();

            }

        }

    );


    /* =====================================================
       49. PAGE RESTORATION
    ===================================================== */

    window.addEventListener(

        "pageshow",

        function (event) {

            if (event.persisted) {

                // Revalidate authentication and data
                // instead of displaying cached records.

                window.location.reload();

            }

        }

    );

    window.addEventListener(

        "pagehide",

        function () {

            stopPolling();

            requestVersion += 1;

        }

    );


    /* =====================================================
       50. INITIALIZE NOTIFICATION SYSTEM
    ===================================================== */

    function initializeNotifications() {

        closePanel();

        soundEnabled = loadSoundPreference();

        updateSoundControl();

        updateFilterButtons();

        updateActionButtons();

        updateConnectionStatus(

            navigator.onLine ? "checking" : "offline",

            navigator.onLine

                ? "Checking notifications..."

                : "You are offline"

        );

        if (

            navigator.onLine &&

            !document.hidden

        ) {

            loadNotifications(false);

            startPolling();

        }

    }

    initializeNotifications();


    /* =====================================================
       END OF NOTIFICATION MANAGEMENT SYSTEM
    ===================================================== */

});


/* =========================================================
   END OF NOTIFICATIONS.JS

   DATUS REPORTCONNECT
   Connecting Schools, Reports and Parents.
========================================================= */