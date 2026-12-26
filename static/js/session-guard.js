(() => {

  const {tag, token, entry} = document.currentScript.dataset;

  const bus = window.BroadcastChannel &&
      new BroadcastChannel("datus.tabs");

  const page = document.documentElement.style;

  const login = () => location.replace("/accounts/login/");


  // Check the current server session.

  async function state(action) {

    const opts = {
      cache: "no-store",
      headers: {"X-Datus-Page": tag},
      signal: AbortSignal.timeout(8000)
    };

    if (action) {
      opts.method = "POST";
      opts.headers["X-CSRFToken"] = token;
      opts.body = new URLSearchParams({action});
    }

    const res = await fetch("/accounts/session/", opts);

    if (res.status === 401 || res.status === 409) {
      return null;
    }

    if (!res.ok) throw Error();

    return res.json();
  }


  // Detect a fresh application launch.

  if (entry === "yes") {

    const launch = new URL(location.href)
        .searchParams.get("datus_launch") === "1";

    const reload = performance
        .getEntriesByType("navigation")[0]?.type === "reload";

    let known = false;

    try {
      known = sessionStorage.datus === tag;
    } catch {}

    const resume = () => location.replace(location.href);

    if (!launch && reload && known) return resume();

    const timer = setTimeout(async () => {

      bus?.close();

      try {
        await state("close");
        login();
      } catch {
        document.body.textContent =
            "Reconnect and refresh to sign in.";
      }

    }, launch ? 0 : 500);

    if (bus && !launch) {

      bus.onmessage = e => {

        if (e.data === "open:" + tag) {
          clearTimeout(timer);
          resume();
        }

      };

      bus.postMessage("check:" + tag);
    }

    return;
  }


  // Record the active application tab.

  try {
    sessionStorage.datus = tag;
  } catch {}

  let end = 0;
  let sent = 0;
  let timer;
  let pending;
  let seq = 0;
  let left = false;

  if (bus) bus.onmessage = e => {

    if (
      !left &&
      e.data === "check:" + tag &&
      Date.now() < end
    ) {
      bus.postMessage("open:" + tag);
    }

  };


  // Monitor inactivity and session expiry.

  async function check(active = false) {

    if (left) return;

    const id = ++seq;
    const now = Date.now();

    if (active) sent = now;

    if (end && now >= end) {
      page.display = "none";
    }

    try {

      const data = await state(
        active ? "activity" : null
      );

      if (id !== seq || left) return;

      if (!data || !(data.remaining > 0)) {
        page.display = "none";
        return login();
      }

      end = now + data.remaining;

      clearTimeout(timer);

      timer = setTimeout(
        () => check(),
        Math.max(1, end - Date.now() + 50)
      );

      if (!document.hidden) page.display = "";

    } catch {

      if (id !== seq || left) return;

      if (!end || Date.now() >= end) {
        page.display = "none";
        return login();
      }

      setTimeout(() => check(), 3000);
    }
  }


  // Recognize genuine user activity.

  function input(e) {

    if (!e.isTrusted || document.hidden || left) return;

    if (end && Date.now() >= end) return check();

    clearTimeout(pending);

    if (Date.now() - sent >= 15000) {

      check(true);

    } else {

      pending = setTimeout(() => {
        if (!document.hidden) check(true);
      }, 500);

    }
  }

  for (const type of [
    "pointermove",
    "pointerdown",
    "keydown",
    "input",
    "wheel",
    "touchstart"
  ]) {

    document.addEventListener(
      type,
      input,
      {capture: true, passive: true}
    );
  }


  // Protect hidden and restored pages.

  document.addEventListener("visibilitychange", () => {

    if (document.hidden) page.display = "none";
    else check();

  });

  addEventListener("pagehide", () => {

    left = true;
    seq++;

    clearTimeout(timer);
    clearTimeout(pending);

    page.display = "none";

  });

  addEventListener("pageshow", e => {

    if (e.persisted) {
      left = false;
      check();
    }

  });

  check(document.referrer.startsWith(location.origin + "/"));

})();
