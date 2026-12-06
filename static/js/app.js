
document.addEventListener("DOMContentLoaded", function () {

    /* =====================================================
       1. ELEMENT REFERENCES
    ===================================================== */

    const html = document.documentElement;

    const layout = document.getElementById("appLayout");
    const sidebar = document.getElementById("appSidebar");
    const sidebarToggle = document.getElementById("sidebarToggle");

    // Support either overlay ID while the HTML is being updated.
    const sidebarOverlay =
        document.getElementById("sidebarOverlay") ||
        document.getElementById("sidebarBackdrop");

    const themeToggle = document.getElementById("themeToggle");

    // Support either notification button ID.
    const notificationToggle =
        document.getElementById("notificationToggle") ||
        document.getElementById("notificationButton");

    const notificationPanel =
        document.getElementById("notificationPanel");

    const mobileQuery = window.matchMedia("(max-width: 700px)");


    /* =====================================================
       2. SAFE LOCAL STORAGE
    ===================================================== */

    function getPreference(key, fallback) {
        try {
            return localStorage.getItem(key) || fallback;
        } catch (error) {
            console.warn("Could not read saved preference:", key);
            return fallback;
        }
    }

    function savePreference(key, value) {
        try {
            localStorage.setItem(key, value);
        } catch (error) {
            console.warn("Could not save preference:", key);
        }
    }


    /* =====================================================
       3. LIGHT AND DARK THEME
    ===================================================== */

    function applyTheme(theme) {

        const selectedTheme = theme === "dark" ? "dark" : "light";

        html.setAttribute("data-theme", selectedTheme);

        if (themeToggle) {

            const icon = themeToggle.querySelector("i");
            const svgIcon = themeToggle.querySelector("svg");

            if (icon) {
                icon.className = selectedTheme === "dark"
                    ? "fa-solid fa-sun"
                    : "fa-solid fa-moon";
            }

            if (svgIcon) {
                svgIcon.innerHTML = selectedTheme === "dark"
                    ? `
                        <circle cx="12" cy="12" r="4"></circle>
                        <path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42
                        m11.3 11.3 1.42 1.42M2 12h2m16 0h2
                        M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"></path>
                    `
                    : `
                        <path d="M20.5 14.5A8.5 8.5 0 0 1
                        9.5 3.5a8.5 8.5 0 1 0 11 11z"></path>
                    `;
            }

            const label = selectedTheme === "dark"
                ? "Switch to light mode"
                : "Switch to dark mode";

            themeToggle.setAttribute("aria-label", label);
            themeToggle.setAttribute("title", label);
        }
    }

    // Load saved theme. Default is light.
    applyTheme(getPreference("datus-theme", "light"));

    themeToggle?.addEventListener("click", function () {

        const currentTheme = html.getAttribute("data-theme");

        const newTheme = currentTheme === "dark"
            ? "light"
            : "dark";

        applyTheme(newTheme);
        savePreference("datus-theme", newTheme);

    });


    /* =====================================================
       4. SIDEBAR MANAGEMENT
    ===================================================== */

    function isMobile() {
        return mobileQuery.matches;
    }

    function closeMobileSidebar() {

        if (!layout) return;

        layout.classList.remove("mobile-sidebar-open");

        sidebarToggle?.setAttribute("aria-expanded", "false");

        document.body.classList.remove("sidebar-open");
    }

    function openMobileSidebar() {

        if (!layout) return;

        layout.classList.add("mobile-sidebar-open");

        sidebarToggle?.setAttribute("aria-expanded", "true");

        document.body.classList.add("sidebar-open");
    }

    function toggleSidebar() {

        if (!layout) return;

        if (isMobile()) {

            const isOpen = layout.classList.contains(
                "mobile-sidebar-open"
            );

            if (isOpen) {
                closeMobileSidebar();
            } else {
                openMobileSidebar();
            }

        } else {

            const isCollapsed = layout.classList.toggle(
                "sidebar-collapsed"
            );

            sidebarToggle?.setAttribute(
                "aria-expanded",
                String(!isCollapsed)
            );

            savePreference(
                "datus-sidebar-collapsed",
                String(isCollapsed)
            );
        }
    }

    // Restore desktop sidebar preference.
    if (layout && !isMobile()) {

        const savedState = getPreference(
            "datus-sidebar-collapsed",
            "false"
        );

        layout.classList.toggle(
            "sidebar-collapsed",
            savedState === "true"
        );

        sidebarToggle?.setAttribute(
            "aria-expanded",
            String(savedState !== "true")
        );
    }

    sidebarToggle?.addEventListener("click", toggleSidebar);

    // Close mobile sidebar when the backdrop is clicked.
    sidebarOverlay?.addEventListener(
        "click",
        closeMobileSidebar
    );

    // Close sidebar after selecting a navigation link on mobile.
    sidebar?.querySelectorAll(".nav-link").forEach(function (link) {

        link.addEventListener("click", function () {

            if (isMobile()) {
                closeMobileSidebar();
            }

        });

    });

    // Handle screen resizing.
    mobileQuery.addEventListener("change", function () {

        closeMobileSidebar();

        if (isMobile()) {

            layout?.classList.remove("sidebar-collapsed");

        } else {

            const savedState = getPreference(
                "datus-sidebar-collapsed",
                "false"
            );

            layout?.classList.toggle(
                "sidebar-collapsed",
                savedState === "true"
            );

        }

    });


    /* =====================================================
       5. NOTIFICATION DROPDOWN
    ===================================================== */

    function closeNotifications() {

        if (!notificationPanel || !notificationToggle) return;

        notificationPanel.hidden = true;

        notificationToggle.setAttribute(
            "aria-expanded",
            "false"
        );
    }

    function toggleNotifications(event) {

        if (!notificationPanel || !notificationToggle) return;

        event.stopPropagation();

        const isOpen = !notificationPanel.hidden;

        notificationPanel.hidden = isOpen;

        notificationToggle.setAttribute(
            "aria-expanded",
            String(!isOpen)
        );
    }

    notificationToggle?.addEventListener(
        "click",
        toggleNotifications
    );

    notificationPanel?.addEventListener(
        "click",
        function (event) {
            event.stopPropagation();
        }
    );

    document.addEventListener("click", function (event) {

        if (
            notificationPanel &&
            notificationToggle &&
            !notificationPanel.hidden &&
            !notificationPanel.contains(event.target) &&
            !notificationToggle.contains(event.target)
        ) {
            closeNotifications();
        }

    });


    /* =====================================================
       6. PASSWORD VISIBILITY
    ===================================================== */

    const passwordToggle = document.getElementById("passwordToggle");

    // Support Django's default password field ID and custom IDs.
    const passwordInput =
        document.getElementById("id_password") ||
        document.getElementById("password");

    if (passwordInput && passwordToggle) {

        passwordToggle.addEventListener("click", function () {

            const isPassword = passwordInput.type === "password";

            passwordInput.type = isPassword ? "text" : "password";

            const label = isPassword
                ? "Hide password"
                : "Show password";

            passwordToggle.setAttribute("aria-label", label);
            passwordToggle.setAttribute("title", label);
            passwordToggle.setAttribute(
                "aria-pressed",
                String(isPassword)
            );

            // Update text only if the control uses text labels.
            if (passwordToggle.tagName === "BUTTON" &&
                !passwordToggle.querySelector("i") &&
                !passwordToggle.querySelector("svg")) {

                passwordToggle.textContent = isPassword
                    ? "Hide"
                    : "Show";
            }

            passwordInput.focus();

        });

    }


    /* =====================================================
       7. KEYBOARD ACCESSIBILITY
    ===================================================== */

    document.addEventListener("keydown", function (event) {

        if (event.key === "Escape") {

            closeMobileSidebar();
            closeNotifications();

        }

    });


    /* =====================================================
       8. INITIAL ACCESSIBILITY STATES
    ===================================================== */

    sidebarToggle?.setAttribute(
        "aria-expanded",
        String(
            layout &&
            !layout.classList.contains("sidebar-collapsed") &&
            !layout.classList.contains("mobile-sidebar-open")
        )
    );

    if (notificationPanel && notificationToggle) {

        notificationToggle.setAttribute(
            "aria-expanded",
            String(!notificationPanel.hidden)
        );

    }

});
