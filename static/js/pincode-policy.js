(function () {
  'use strict';
  var allowed = '600073';
  var message = 'Currently available only in pincode 600073 (Selaiyur).';
  function isPin(input) {
    var name = (input.name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
    return /pincode|postalcode|zipcode/.test(name) || /^(pin|pins|servicepins|targetpins)$/.test(name) ||
      input.autocomplete === 'postal-code' || input.hasAttribute('data-pinlookup') || input.hasAttribute('data-area-lookup');
  }
  function validate(input) {
    if (input.disabled) return true;
    var value = input.value.trim();
    if (input.tagName === 'SELECT' && value && input.selectedOptions.length) {
      value = (input.selectedOptions[0].textContent.match(/\b[1-9][0-9]{5}\b/) || [value])[0];
    }
    var valid = !value || value.split(/[,;\s]+/).every(function (pin) { return pin === allowed; });
    input.setCustomValidity(valid ? '' : message);
    return valid;
  }
  function init(root) {
    root.querySelectorAll('input,textarea,select').forEach(function (input) {
      if (!isPin(input) || input.dataset.pinPolicy) return;
      input.dataset.pinPolicy = '600073';
      input.title = message;
      if (input.tagName === 'INPUT' && input.type !== 'hidden') {
        input.inputMode = 'numeric';
        if (!/preferredpincode$|servicepins|targetpins|pincodes/.test((input.name || '').replace(/_/g, ''))) {
          input.pattern = allowed;
          input.maxLength = 6;
          input.placeholder = allowed;
        }
      }
      input.addEventListener('input', function () { validate(input); });
      input.addEventListener('change', function () { validate(input); });
      validate(input);
      if (input.type !== 'hidden') {
        var hint = document.createElement('small');
        hint.textContent = 'Available in 600073 (Selaiyur) only.';
        hint.style.cssText = 'display:block;margin-top:4px;font-size:12px;color:inherit;line-height:1.5';
        hint.id = 'pin-policy-hint-' + (++hintNumber);
        input.setAttribute('aria-describedby', ((input.getAttribute('aria-describedby') || '') + ' ' + hint.id).trim());
        input.insertAdjacentElement('afterend', hint);
      }
    });
  }
  var hintNumber = 0;
  document.addEventListener('submit', function (event) {
    if (!event.target.querySelectorAll) return;
    var invalid = Array.from(event.target.querySelectorAll('input,textarea,select')).find(function (input) {
      return isPin(input) && !validate(input);
    });
    if (invalid) {
      event.preventDefault();
      event.stopImmediatePropagation();
      invalid.reportValidity();
    }
  }, true);
  function start() {
    init(document);
    new MutationObserver(function (changes) {
      changes.forEach(function (change) {
        change.addedNodes.forEach(function (node) {
          if (node.nodeType === 1) init(node.parentElement || node);
        });
      });
    }).observe(document.body, {childList: true, subtree: true});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
