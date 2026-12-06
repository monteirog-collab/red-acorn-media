// Sign-up handler. Posts to the Brevo hosted form endpoint, then sends the visitor to thanks.html.
// Set FORM_URL to the Brevo form "action" URL (https://xxxx.sibforms.com/serve/....).
const FORM_URL = "";

document.querySelectorAll("form[data-signup]").forEach((form) => {
  const msg = form.querySelector(".form-msg");
  const btn = form.querySelector("button");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = form.EMAIL;
    msg.className = "form-msg";
    if (!email.value || !email.checkValidity()) {
      msg.textContent = "Please enter a valid email address.";
      msg.classList.add("err");
      email.focus();
      return;
    }
    if (form.email_address_check.value) return; // bot
    if (!FORM_URL) {
      msg.textContent = "Sign-up opens very soon. Thanks for your patience!";
      return;
    }
    btn.disabled = true;
    const data = new URLSearchParams({ EMAIL: email.value.trim(), email_address_check: "", locale: "en" });
    try {
      await fetch(FORM_URL, { method: "POST", mode: "no-cors", body: data });
      location.href = "thanks.html";
    } catch {
      msg.textContent = "Something went wrong. Please try again in a moment.";
      msg.classList.add("err");
      btn.disabled = false;
    }
  });
});
