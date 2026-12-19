(function () {
  const form = document.getElementById("read-form");
  if (!form) return;

  const input = document.getElementById("image");
  const drop = document.getElementById("drop");
  const title = document.getElementById("drop-title");
  const submit = document.getElementById("submit");
  const source = document.getElementById("source");
  const defaultTitle = title.textContent;

  function showChoice() {
    const n = input.files.length;
    title.textContent = n === 0 ? defaultTitle : n === 1 ? input.files[0].name : n + " photos selected";
  }
  input.addEventListener("change", showChoice);

  ["dragenter", "dragover"].forEach(function (ev) {
    drop.addEventListener(ev, function () { drop.classList.add("is-over"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    drop.addEventListener(ev, function () { drop.classList.remove("is-over"); });
  });

  form.addEventListener("submit", function (e) {
    if (input.files.length === 0) {
      e.preventDefault();
      title.textContent = "Choose at least one photo first";
      return;
    }
    submit.disabled = true;
    submit.textContent = "Reading…";
  });

  // ---- camera -------------------------------------------------------------
  const camera = document.getElementById("camera");
  const video = document.getElementById("video");
  const canvas = document.getElementById("canvas");
  const err = document.getElementById("camera-err");
  let stream = null;

  function stopCamera() {
    if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
    stream = null;
    camera.hidden = true;
  }

  document.getElementById("camera-open").addEventListener("click", async function () {
    err.hidden = true;
    camera.hidden = false;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      video.srcObject = stream;
      await video.play();
    } catch (e) {
      err.textContent = "Camera not available. Allow camera access in your browser (it needs https or localhost), or upload a photo instead.";
      err.hidden = false;
    }
  });

  document.getElementById("camera-close").addEventListener("click", stopCamera);

  document.getElementById("snap").addEventListener("click", function () {
    if (!video.videoWidth) return;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob(function (blob) {
      if (!blob) return;
      const file = new File([blob], "camera-" + Date.now() + ".jpg", { type: "image/jpeg" });
      const dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      source.value = "camera";
      stopCamera();
      form.requestSubmit();
    }, "image/jpeg", 0.92);
  });
})();
