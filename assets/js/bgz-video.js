document.querySelectorAll("[data-video-player]").forEach((player) => {
  const frame = player.querySelector("[data-video-frame]");
  const poster = player.querySelector("[data-video-poster]");
  const play = player.querySelector("[data-video-play]");
  const choices = [...player.querySelectorAll("[data-video-embed]")];
  const preferred = choices.find((button) => button.dataset.videoProvider === "odysee") ?? choices[0];
  if (!preferred) return;

  const loadPlayer = (button) => {
    const url = new URL(button.dataset.videoEmbed);
    if (button.dataset.videoProvider === "odysee") url.searchParams.set("autoplay", "true");
    const iframe = document.createElement("iframe");
    iframe.title = button.textContent.trim();
    iframe.allow = "autoplay; fullscreen";
    iframe.allowFullscreen = true;
    iframe.referrerPolicy = "no-referrer";
    iframe.src = url.href;
    frame.replaceChildren(iframe);
    poster.hidden = true;
    choices.forEach((choice) => choice.setAttribute("aria-pressed", String(choice === button)));
  };

  choices.forEach((button) => {
    button.hidden = false;
    button.addEventListener("click", () => loadPlayer(button));
  });
  play.hidden = false;
  play.addEventListener("click", () => {
    loadPlayer(preferred);
    preferred.focus({ preventScroll: true });
  });
});
