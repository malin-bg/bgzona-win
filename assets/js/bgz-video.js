document.querySelectorAll("[data-video-player]").forEach((player) => {
  const frame = player.querySelector("[data-video-frame]");
  const poster = player.querySelector("[data-video-poster]");
  player.querySelectorAll("[data-video-embed]").forEach((button) => {
    button.hidden = false;
    button.addEventListener("click", () => {
      const iframe = document.createElement("iframe");
      iframe.title = button.textContent.trim();
      iframe.allowFullscreen = true;
      iframe.referrerPolicy = "no-referrer";
      iframe.src = button.dataset.videoEmbed;
      frame.replaceChildren(iframe);
      poster.hidden = true;
    });
  });
});
