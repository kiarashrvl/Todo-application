const messageModalSection = document.querySelector(".message-modal--section");
const successModal = document.querySelector(".success--modal");
const warningModal = document.querySelector(".warning--modal");
const failedModal = document.querySelector(".failed--modal");

function showSuccessModal(message) {
  successModal.querySelector("p").textContent = message;
  messageModalSection.classList.remove("hidden");
  successModal.classList.remove("hidden");
}

function showWarningModal(message) {
  warningModal.querySelector("p").textContent = message;
  messageModalSection.classList.remove("hidden");
  warningModal.classList.remove("hidden");
}

function showFailedModal(message, status) {
  failedModal.querySelector("p").textContent = message;
  failedModal.querySelector("h3").textContent = status;
  messageModalSection.classList.remove("hidden");
  failedModal.classList.remove("hidden");
}

function closeMessageModal() {
  messageModalSection.classList.add("hidden");
  successModal.classList.add("hidden");
  warningModal.classList.add("hidden");
  failedModal.classList.add("hidden");
}

function closeContentModal() {
  document.querySelector(".modal-section").classList.add("hidden");
  document.querySelector(".create-todo--modal")?.classList.add("hidden");
  document.querySelector(".edit-todo--modal")?.classList.add("hidden");
}

function showCreateTodoModal() {
  document.getElementById("createTodoTitle").value = "";
  document.getElementById("createTodoDescription").value = "";
  document.getElementById("createTodoPriority").value = 3;
  document.querySelector(".modal-section").classList.remove("hidden");
  document.querySelector(".create-todo--modal").classList.remove("hidden");
}

function setTodoFlash(type, message, status) {
  const flash = { type, message };
  if (status !== undefined) flash.status = status;
  sessionStorage.setItem("todoFlash", JSON.stringify(flash));
}

function clearTodoFlash() {
  sessionStorage.removeItem("todoFlash");
}

function showTodoFlash() {
  const flash = sessionStorage.getItem("todoFlash");
  if (!flash) return;

  clearTodoFlash();
  const { type, message, status } = JSON.parse(flash);

  if (type === "success") {
    showSuccessModal(message);
  } else if (type === "error") {
    showFailedModal(message, status);
  }
}

messageModalSection.addEventListener("click", (e) => {
  if (e.target === messageModalSection) {
    closeMessageModal();
  }
});

document.querySelectorAll(".close-message--modal").forEach((btn) => {
  btn.addEventListener("click", closeMessageModal);
});

document.querySelectorAll(".open-create-todo-modal").forEach((btn) => {
  btn.addEventListener("click", showCreateTodoModal);
});

showTodoFlash();
