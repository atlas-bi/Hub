(function () {
  document.addEventListener('click', function (e) {
    if (e.target.closest('.toggle-pass')) {
      togglePassword(e.target.closest('.toggle-pass'));
    } else if (e.target.closest('.em-secretShow')) {
      e.preventDefault();
      toggleSecret(e.target.closest('.em-secret'));
    } else if (e.target.closest('.em-secretCopy')) {
      e.preventDefault();
      copySecret(e.target.closest('.em-secret'));
    } else if (e.target.closest('.em-paramToggle')) {
      toggleParams(e.target.closest('.em-params'));
    }
  });

  function togglePassword(target) {
    var input = target.parentElement.parentElement.querySelector('input'),
      icon = target.querySelector('i.fas'),
      sensitive_input = target.querySelector('input');

    input.type = input.type === 'text' ? 'password' : 'text';
    icon.classList.remove('fa-eye', 'fa-eye-slash');

    if (input.type === 'text') {
      icon.classList.add('fa-eye-slash');
      if (sensitive_input) {
        sensitive_input.value = 0;
      }
    } else {
      icon.classList.add('fa-eye');
      if (sensitive_input) {
        sensitive_input.value = 1;
      }
    }
  }

  function toggleSecret(secret) {
    if (secret.dataset.revealed === 'true') {
      hideSecret(secret);
      return;
    }
    requestSecret(secret, 'reveal', function (value) {
      setCode(secret.querySelector('.em-secretValue'), value);
      secret.dataset.revealed = 'true';
      secret.querySelector('.em-secretShow').textContent = 'Hide';
      secret.hideTimer = window.setTimeout(function () {
        hideSecret(secret);
      }, 30000);
    });
  }

  function copySecret(secret) {
    var copy = secret.querySelector('.em-secretCopy');
    requestSecret(secret, 'copy', function (value) {
      copyText(value);
      copy.textContent = 'Copied';
      window.setTimeout(function () {
        copy.textContent = 'Copy';
      }, 2000);
    });
  }

  function hideSecret(secret) {
    window.clearTimeout(secret.hideTimer);
    setCode(secret.querySelector('.em-secretValue'), secret.dataset.masked);
    delete secret.dataset.revealed;
    secret.querySelector('.em-secretShow').textContent = 'Show';
  }

  function setCode(element, value) {
    element.textContent = value;
    if (window.Prism && element.className.indexOf('language-') !== -1) {
      window.Prism.highlightElement(element);
    }
  }

  function toggleParams(box) {
    var code = box.querySelector('code');
    if (box.dataset.revealed === 'true') {
      window.clearTimeout(box.hideTimer);
      setCode(code, box.dataset.masked);
      delete box.dataset.revealed;
      return;
    }
    box.dataset.masked = code.textContent;
    box.querySelectorAll('.em-paramSecret').forEach(function (secret) {
      requestSecret(secret, 'reveal', function (value) {
        var lines = code.textContent.split('\n').map(function (line) {
          return line === secret.dataset.key + '=*******'
            ? secret.dataset.key + '=' + value
            : line;
        });
        setCode(code, lines.join('\n'));
      });
    });
    box.dataset.revealed = 'true';
    box.hideTimer = window.setTimeout(function () {
      setCode(code, box.dataset.masked);
      delete box.dataset.revealed;
    }, 30000);
  }

  function requestSecret(secret, action, done) {
    var q = new XMLHttpRequest();
    q.open('post', secret.dataset.secretUrl, true);
    q.setRequestHeader('X-CSRFToken', window.csrfToken());
    q.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
    q.onload = function () {
      if (q.status === 200) {
        done(JSON.parse(q.responseText).value);
      }
    };
    q.send('action=' + action);
  }

  function copyText(value) {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(value).catch(function () {
        copyWithTextarea(value);
      });
      return;
    }
    copyWithTextarea(value);
  }

  function copyWithTextarea(value) {
    var txt = document.createElement('textarea');
    txt.value = value;
    txt.setAttribute('readonly', '');
    txt.style.position = 'absolute';
    txt.style.left = '-9999px';
    document.body.appendChild(txt);
    txt.select();
    document.execCommand('copy');
    document.body.removeChild(txt);
  }
})();
