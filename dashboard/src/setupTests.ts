/** What jsdom leaves out: showing the browser's own dialog. */
HTMLDialogElement.prototype.showModal = function showModal() {
  this.open = true;
};
