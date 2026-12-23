// Signing in, and the first page of a new Plugway, which makes the owner's account.
import * as api from "../api.js";
import { button, failed, field, h, run } from "../ui.js";
import { sock } from "../sock.js";

export const PASSWORD_MIN = 10;
export const PASSWORD_HINT = `At least ${PASSWORD_MIN} characters.`;
const device = "Web browser";

export async function mount(root, done) {
  document.title = "Sign in · Plugway";
  const box = h("div", { class: "door" });
  root.append(box);
  let info;
  try {
    info = await api.get("/auth/state");
  } catch (error) {
    root.replaceChildren(failed(error, () => { root.replaceChildren(); mount(root, done); }));
    return;
  }
  draw(info.needs_owner ? "owner" : "signin");

  function draw(kind) {
    const fresh = kind !== "signin";
    const email = h("input", { type: "email", name: "email", autocomplete: "username", required: true, "data-focus": true });
    const name = h("input", { type: "text", name: "name", autocomplete: "name", maxlength: 80 });
    const password = h("input", {
      type: "password", name: "password", required: true, autocomplete: fresh ? "new-password" : "current-password",
      ...(fresh && { minlength: PASSWORD_MIN }),
    });
    const problem = h("p", { class: "result bad", role: "alert" });
    const go = h("button", { class: "btn primary" }, fresh ? "Make the account" : "Sign in");
    const face = sock(fresh ? "on" : "asleep", { size: 104, blinks: true });
    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        problem.textContent = "";
        run(go, async () => {
          try {
            const body = { email: email.value.trim(), password: password.value, device };
            await api.post(fresh ? "/auth/register" : "/auth/login", fresh ? { ...body, name: name.value.trim() } : body);
          } catch (error) {
            problem.textContent = error.message;
            password.select();
            return;
          }
          face.dataset.state = "on";
          await done();
        });
      },
    },
    field("Email", email),
    fresh && field("Name", name, "Shown in the activity list. You can leave it empty."),
    field("Password", password, fresh && PASSWORD_HINT),
    problem, go);
    // Sock wakes up as soon as somebody starts typing.
    if (!fresh) form.addEventListener("input", () => { face.dataset.state = password.value ? "on" : "waking"; });

    box.replaceChildren(...[
      face,
      h("h1", {}, kind === "owner" ? "Every tool, one plug." : kind === "register" ? "Make an account" : "Sign in to Plugway"),
      kind === "owner" && h("p", { class: "lead" }, "This is a new Plugway. The first account owns it, and nobody else can make one unless you allow it."),
      form,
      !info.needs_owner && info.registration_open
        && button(fresh ? "Sign in instead" : "Make an account", () => draw(fresh ? "signin" : "register"), "link"),
    ].filter(Boolean));
    email.focus();
  }
}
