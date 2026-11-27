
import asyncio
import uuid
import socket
import ipaddress
from urllib.parse import urlparse
from datetime import datetime, timezone
from time import perf_counter

from playwright.sync_api import sync_playwright
from .config import DEMO_URL, SCREENSHOTS
from .accessibility import check_accessibility



def _request_is_public(url):
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower().rstrip(".")
        addresses = {ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(
            host, parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM
        )}
        return bool(addresses) and all(ip.is_global for ip in addresses)
    except Exception:
        return False


def run_generic_persona_sync(persona, target_url):
    """Read-only, conservative exploration of an arbitrary public website."""
    run_id = uuid.uuid4().hex[:10]
    folder = SCREENSHOTS / run_id
    folder.mkdir(parents=True, exist_ok=False)
    steps, accessibility, errors = [], [], []
    started = perf_counter()
    browser = page = None
    vision = persona.get("abilities", {}).get("vision", "normal")
    viewport = {"width": 960, "height": 900} if vision == "low" else {"width": 1365, "height": 900} if vision == "reduced" else {"width": 1280, "height": 800}

    def capture(number, action, target, observation=""):
        filename = f"{number:02d}.png"
        page.screenshot(path=str(folder / filename), full_page=True)
        steps.append({
            "step": number, "action": action, "target": target,
            "url": page.url, "screenshot": f"/screenshots/{run_id}/{filename}",
            "observation": observation,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=viewport,
                device_scale_factor=1.5 if vision == "low" else 1,
                reduced_motion="reduce" if vision == "low" else "no-preference"
            )
            page = context.new_page()
            page.set_default_timeout(8000)
            def record_page_error(exc):
                message = str(exc)
                # Chromium may emit this for an optional audio/video source. It is
                # a media playback diagnostic, not a failed UX journey.
                if "no supported source was found" in message.lower():
                    return
                errors.append(f"Browser JavaScript error: {message[:300]}")
            page.on("pageerror", record_page_error)
            # Apply the public-network restriction to redirects and subresource requests too.
            page.route("**/*", lambda route: route.continue_() if _request_is_public(route.request.url) else route.abort())
            response = page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
            if response and response.status >= 400:
                raise RuntimeError(f"Website returned HTTP {response.status}")
            page.wait_for_timeout(400)
            capture(1, "Open website", "Homepage")
            accessibility.extend({"step": 1, **x} for x in check_accessibility(page))

            # Explore up to three safe, same-origin navigation controls.
            # Never submit forms or trigger transactional/destructive controls.
            visited = {page.url}
            blocked = ("buy", "purchase", "pay", "checkout", "place order",
                       "submit", "delete", "remove", "logout", "sign out",
                       "unsubscribe", "cancel", "confirm", "book now")
            for step_no in range(2, 5):
                candidates = page.locator("a[href]").evaluate_all("""
                    els => els.map((el, i) => {
                      const r = el.getBoundingClientRect(), s = getComputedStyle(el);
                      return {i, text: (el.innerText || el.getAttribute('aria-label') ||
                        el.getAttribute('title') || '').trim(), href: el.href,
                        visible: r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'};
                    })
                """)
                origin = page.evaluate("location.origin")
                choice = next((c for c in candidates if c["visible"]
                    and c["text"] and not any(w in (c["text"] + " " + c["href"]).lower() for w in blocked)
                    and c["href"].startswith(origin) and c["href"] not in visited), None)
                if not choice:
                    break
                try:
                    page.locator("a[href]").nth(choice["i"]).click(timeout=4000)
                    page.wait_for_load_state("domcontentloaded", timeout=5000)
                    page.wait_for_timeout(250)
                    visited.add(page.url)
                    capture(step_no, "Explore navigation", choice["text"][:80])
                    accessibility.extend({"step": step_no, **x} for x in check_accessibility(page))
                except Exception as exc:
                    errors.append(f"Safe exploration stopped: {str(exc)[:180]}")
                    break

            forms = page.locator("form").count()
            controls = page.locator("input, textarea, select").count()
            if steps:
                steps[-1]["observation"] = (
                    f"Read-only exploration. Found {forms} form(s) and {controls} form control(s). "
                    "Forms were not submitted and no purchases or irreversible actions were performed."
                )
            context.close()
            browser.close()
            browser = None
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        if page is not None:
            try:
                capture(len(steps) + 1, "Stop", "Journey error", str(exc)[:500])
            except Exception:
                pass
        if browser is not None:
            try: browser.close()
            except Exception: pass

    # Merge the same rule across pages into one report item. Keep page/step
    # references and sum affected elements rather than rendering repeated cards.
    merged = {}
    for item in accessibility:
        key = (item.get("title"), item.get("recommendation"))
        if key not in merged:
            merged[key] = {**item, "steps": [], "pages": [], "affected_count": 0}
        current = merged[key]
        step = item.get("step")
        if step is not None and step not in current["steps"]:
            current["steps"].append(step)
        page_url = steps[step - 1].get("url") if step and step <= len(steps) else None
        if page_url and page_url not in current["pages"]:
            current["pages"].append(page_url)
        current["affected_count"] += int(item.get("affected_count", 1))
        # Retain a compact set of representative examples.
        current["examples"] = list(dict.fromkeys(current.get("examples", []) + item.get("examples", [])))[:5]
    final_accessibility = []
    for item in merged.values():
        item["steps"] = sorted(item["steps"])
        if item["steps"]:
            item["step"] = item["steps"][0]
        if item.get("pages"):
            item["evidence"] = (
                f"Detected {item['affected_count']} affected element(s) across "
                f"{len(item['pages'])} visited page(s). "
                f"Original sample: {item.get('evidence', '')}"
            )
        final_accessibility.append(item)

    errors = list(dict.fromkeys(errors))
    status = "completed" if steps and not errors else "incomplete" if steps else "failed"
    return {
        "persona": persona, "run_id": run_id, "completed": bool(steps),
        "status": status, "steps": steps, "accessibility": final_accessibility,
        "errors": errors, "duration_seconds": round(perf_counter() - started, 2),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "execution_mode": "read_only_generic",
        "task_completion_verified": False
    }

def run_persona_sync(persona, target_url=DEMO_URL):
    if target_url.rstrip('/') != DEMO_URL.rstrip('/'):
        return run_generic_persona_sync(persona, target_url)
    run_id = uuid.uuid4().hex[:10]
    folder = SCREENSHOTS / run_id
    folder.mkdir(parents=True, exist_ok=False)

    steps = []
    accessibility = []
    errors = []
    started = perf_counter()
    completed = False
    browser = None
    page = None

    vision = persona.get("abilities", {}).get("vision", "normal")
    viewport = (
        {"width": 960, "height": 900} if vision == "low"
        else {"width": 1365, "height": 900} if vision == "reduced"
        else {"width": 1280, "height": 800}
    )

    def screenshot(number, action, target, observation=""):
        filename = f"{number:02d}.png"
        page.screenshot(path=str(folder / filename), full_page=True)
        steps.append({
            "step": number,
            "action": action,
            "target": target,
            "url": page.url,
            "screenshot": f"/screenshots/{run_id}/{filename}",
            "observation": observation,
            "timestamp": datetime.now(timezone.utc).isoformat()
        })

    def activate(locator, description):
        if locator.count() == 0:
            raise RuntimeError(f"Control not found: {description}")

        control = locator.first

        if not control.is_visible():
            raise RuntimeError(f"Control not visible: {description}")

        if not control.is_enabled():
            raise RuntimeError(f"Control disabled: {description}")

        if persona.get("id") == "low_vision":
            control.focus()
            page.keyboard.press("Enter")
        else:
            control.click(timeout=10000)

        if persona.get("id") == "elderly":
            page.wait_for_timeout(300)

    def fill_field(label, value):
        field = page.get_by_placeholder(label, exact=True)
        if field.count() == 0:
            raise RuntimeError(f"Form field not found: {label}")
        field.first.fill(value)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            context = browser.new_context(
                viewport=viewport,
                device_scale_factor=1.5 if vision == "low" else 1,
                reduced_motion="reduce" if vision == "low"
                else "no-preference"
            )

            page = context.new_page()
            page.set_default_timeout(10000)
            def record_demo_page_error(exc):
                message = str(exc)
                if "no supported source was found" in message.lower():
                    return
                errors.append(f"Browser JavaScript error: {message[:300]}")
            page.on("pageerror", record_demo_page_error)

            response = page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=30000
            )

            if response and response.status >= 400:
                raise RuntimeError(
                    f"Website returned HTTP {response.status}"
                )

            screenshot(1, "Open", "Homepage")

            accessibility.extend(
                {"step": 1, **x} for x in check_accessibility(page)
            )

            if persona.get("id") == "first_time":
                activate(
                    page.get_by_role(
                        "button", name="Start Shopping", exact=True
                    ),
                    "Start Shopping"
                )
            else:
                activate(
                    page.get_by_role(
                        "button", name="Products", exact=True
                    ),
                    "Products"
                )

            screenshot(2, "Navigate", "Products")

            accessibility.extend(
                {"step": 2, **x} for x in check_accessibility(page)
            )

            activate(
                page.get_by_role("button", name="View", exact=True),
                "View"
            )
            screenshot(3, "Inspect", "Product details")

            activate(
                page.get_by_role("button", name="Add Product", exact=True),
                "Add Product"
            )
            screenshot(4, "Add to cart", "Cart")

            proceed = page.get_by_role(
                "button", name="Proceed", exact=True
            )

            if proceed.count() == 0:
                raise RuntimeError("Proceed button not found")

            actual_label = proceed.first.inner_text().strip()

            activate(proceed, "Proceed")

            screenshot(
                5, "Continue", "Checkout",
                f"Actual checkout button label: {actual_label}"
            )

            accessibility.extend(
                {"step": 5, **x} for x in check_accessibility(page)
            )

            activate(
                page.get_by_role("button", name="Submit", exact=True),
                "Submit"
            )

            page.wait_for_timeout(150)

            body = page.locator("body").inner_text()

            validation = ""
            for text in (
                "Invalid input",
                "required",
                "Please enter",
                "Please fill"
            ):
                if text.lower() in body.lower():
                    validation = text
                    break

            observation = (
                f"Observed validation message: {validation}"
                if validation else
                "No recognized validation message was detected."
            )

            screenshot(
                6, "Submit empty form",
                "Checkout validation", observation
            )

            fill_field("Name", "Test User")
            fill_field("Email", "test@example.com")
            fill_field("Address", "123 Test Street")
            fill_field("City", "Bengaluru")
            fill_field("Pincode", "560001")

            screenshot(7, "Complete fields", "Checkout form")

            activate(
                page.get_by_role("button", name="Submit", exact=True),
                "Submit"
            )

            page.wait_for_timeout(300)

            confirmation = page.get_by_text(
                "Order placed successfully!", exact=True
            )

            completed = (
                confirmation.count() > 0
                and confirmation.first.is_visible()
            )

            screenshot(
                8,
                "Submit",
                "Order confirmation",
                "Actual order confirmation observed."
                if completed else
                "Expected order confirmation was not found."
            )

            accessibility.extend(
                {"step": 8, **x} for x in check_accessibility(page)
            )

            context.close()
            browser.close()
            browser = None

    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")

        if page is not None:
            try:
                screenshot(
                    len(steps) + 1,
                    "Stop",
                    "Journey error",
                    str(exc)[:500]
                )
            except Exception:
                pass

        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass

    unique = {}
    for item in accessibility:
        key = (
            item.get("title"),
            item.get("evidence"),
            item.get("step")
        )
        unique[key] = item

    status = (
        "completed" if completed
        else "incomplete" if steps
        else "failed"
    )

    return {
        "persona": persona,
        "run_id": run_id,
        "completed": completed,
        "status": status,
        "steps": steps,
        "accessibility": list(unique.values()),
        "errors": errors,
        "duration_seconds": round(perf_counter() - started, 2),
        "created_at": datetime.now(timezone.utc).isoformat()
    }


async def run_persona(persona, target_url=DEMO_URL):
    return await asyncio.to_thread(run_persona_sync, persona, target_url)


async def run_all(personas, target_url=DEMO_URL):
    results = []

    for persona in personas:
        results.append(await run_persona(persona, target_url))

    return results
