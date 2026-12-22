/* SubmitFlow UI scripts
 * CSP（script-src 'self'）に対応するため、インラインスクリプトやイベント属性は使わず
 * data 属性で振る舞いを宣言する。
 *
 *   data-dialog-open="id"   クリックで <dialog id="id"> を開く
 *   data-dialog-close       クリックで親の <dialog> を閉じる
 *   data-confirm="message"  （form）送信前に確認ダイアログを表示
 *   data-copy="id"          クリックで要素の内容をクリップボードにコピー
 *   data-autosubmit         （input/select）変更時にフォームを送信
 *   data-print              クリックで印刷
 *   data-nav-toggle         （スタッフ画面・スマホ）サイドバーの開閉
 *   data-dismiss            クリックで親の .alert を閉じる
 *   .dropzone               ファイル選択のドラッグ＆ドロップと事前チェック
 */
(function () {
  'use strict';

  function closest(el, selector) {
    return el && el.closest ? el.closest(selector) : null;
  }

  // ---------------------------------------------------------------- dialogs
  function openDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.showModal === 'function') {
      dialog.showModal();
    } else {
      dialog.setAttribute('open', '');
    }
    var focusTarget = dialog.querySelector('[autofocus], input:not([type=hidden]), textarea, select');
    if (focusTarget) focusTarget.focus();
  }

  document.addEventListener('click', function (e) {
    var opener = closest(e.target, '[data-dialog-open]');
    if (opener) {
      e.preventDefault();
      openDialog(document.getElementById(opener.getAttribute('data-dialog-open')));
      return;
    }
    var closer = closest(e.target, '[data-dialog-close]');
    if (closer) {
      e.preventDefault();
      var dlg = closest(closer, 'dialog');
      if (dlg) dlg.close();
      return;
    }
    // ダイアログ外（背景）クリックで閉じる
    if (e.target.tagName === 'DIALOG' && e.target.open) {
      var rect = e.target.getBoundingClientRect();
      var inside = e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom;
      if (!inside) e.target.close();
      return;
    }

    var copyBtn = closest(e.target, '[data-copy]');
    if (copyBtn) {
      e.preventDefault();
      copyText(document.getElementById(copyBtn.getAttribute('data-copy')), copyBtn);
      return;
    }

    if (closest(e.target, '[data-print]')) {
      e.preventDefault();
      window.print();
      return;
    }

    var navToggle = closest(e.target, '[data-nav-toggle]');
    if (navToggle) {
      e.preventDefault();
      var app = document.querySelector('.app');
      if (app) app.classList.toggle('nav-open');
      return;
    }

    var dismiss = closest(e.target, '[data-dismiss]');
    if (dismiss) {
      var alertEl = closest(dismiss, '.alert');
      if (alertEl) alertEl.remove();
    }
  });

  // ----------------------------------------------------------------- copy
  function copyText(source, button) {
    if (!source) return;
    var text = 'value' in source ? source.value : source.textContent;
    var done = function () {
      var original = button.getAttribute('data-label') || button.innerHTML;
      button.setAttribute('data-label', original);
      button.textContent = 'コピーしました';
      button.classList.add('btn-success');
      setTimeout(function () {
        button.innerHTML = original;
        button.classList.remove('btn-success');
      }, 1800);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, function () { legacyCopy(source, done); });
    } else {
      legacyCopy(source, done);
    }
  }

  function legacyCopy(source, done) {
    try {
      if (source.select) {
        source.select();
      } else {
        var range = document.createRange();
        range.selectNodeContents(source);
        var sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
      if (document.execCommand('copy')) done();
    } catch (err) {
      window.alert('コピーできませんでした。手動で選択してコピーしてください。');
    }
  }

  // ------------------------------------------------- confirm / double submit
  document.addEventListener('submit', function (e) {
    var form = e.target;
    var message = form.getAttribute('data-confirm');
    if (message && !window.confirm(message)) {
      e.preventDefault();
      return;
    }
    if (form.getAttribute('method') && form.getAttribute('method').toLowerCase() === 'post') {
      // 二重送信防止
      if (form.dataset.submitting === '1') {
        e.preventDefault();
        return;
      }
      form.dataset.submitting = '1';
      var buttons = form.querySelectorAll('button[type=submit], button:not([type])');
      Array.prototype.forEach.call(buttons, function (b) {
        b.setAttribute('aria-disabled', 'true');
        if (b.hasAttribute('data-loading')) b.textContent = b.getAttribute('data-loading');
      });
    }
  }, false);

  // ページが bfcache から戻ったときにボタンを元に戻す
  window.addEventListener('pageshow', function () {
    Array.prototype.forEach.call(document.querySelectorAll('form[data-submitting]'), function (form) {
      delete form.dataset.submitting;
      Array.prototype.forEach.call(form.querySelectorAll('[aria-disabled]'), function (b) {
        b.removeAttribute('aria-disabled');
      });
    });
  });

  document.addEventListener('change', function (e) {
    if (e.target.hasAttribute && e.target.hasAttribute('data-autosubmit') && e.target.form) {
      if (typeof e.target.form.requestSubmit === 'function') {
        e.target.form.requestSubmit();
      } else {
        e.target.form.submit();
      }
    }
  });

  // -------------------------------------------------------------- dropzone
  function formatBytes(n) {
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    return (n / 1024 / 1024).toFixed(1) + ' MB';
  }

  function initDropzone(zone) {
    var input = zone.querySelector('input[type=file]');
    if (!input) return;
    var maxBytes = parseInt(zone.getAttribute('data-max-bytes') || '0', 10);
    var allowed = (zone.getAttribute('data-accept') || '').toLowerCase().split(',').filter(Boolean);
    var idle = zone.querySelector('.dz-idle');
    var selected = zone.querySelector('.dz-selected');
    var error = zone.querySelector('.dz-error');
    var form = input.form;
    var submit = form ? form.querySelector('[type=submit]') : null;

    function reset() {
      zone.classList.remove('has-file', 'has-error');
      if (idle) idle.hidden = false;
      if (selected) selected.hidden = true;
      if (error) error.hidden = true;
    }

    function check() {
      reset();
      var file = input.files && input.files[0];
      if (!file) return;
      var name = file.name;
      var ext = name.lastIndexOf('.') >= 0 ? name.slice(name.lastIndexOf('.')).toLowerCase() : '';
      var problem = '';
      if (allowed.length && allowed.indexOf(ext) === -1) {
        problem = 'この形式（' + (ext || '拡張子なし') + '）のファイルは提出できません。';
      } else if (maxBytes && file.size > maxBytes) {
        problem = 'ファイルサイズ（' + formatBytes(file.size) + '）が上限（' + formatBytes(maxBytes) + '）を超えています。';
      } else if (file.size === 0) {
        problem = '空のファイルは提出できません。';
      }
      if (idle) idle.hidden = true;
      if (problem) {
        zone.classList.add('has-error');
        if (error) { error.textContent = problem; error.hidden = false; }
        input.setCustomValidity(problem);
      } else {
        zone.classList.add('has-file');
        if (selected) { selected.textContent = name + '（' + formatBytes(file.size) + '）'; selected.hidden = false; }
        input.setCustomValidity('');
      }
      if (submit) submit.disabled = !!problem;
    }

    input.addEventListener('change', check);
    ['dragenter', 'dragover'].forEach(function (type) {
      zone.addEventListener(type, function () { zone.classList.add('is-dragover'); });
    });
    ['dragleave', 'drop'].forEach(function (type) {
      zone.addEventListener(type, function () { zone.classList.remove('is-dragover'); });
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll('.dropzone'), initDropzone);

  // ESC でスマホのサイドバーを閉じる
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      var app = document.querySelector('.app.nav-open');
      if (app) app.classList.remove('nav-open');
    }
  });
})();
