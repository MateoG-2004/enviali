(function () {
  function positionIndicator(containerEl, activeEl, indicatorEl) {
    if (!containerEl || !activeEl || !indicatorEl) return;
    var cRect = containerEl.getBoundingClientRect();
    var aRect = activeEl.getBoundingClientRect();
    if (!aRect.width) return;
    var x = aRect.left - cRect.left;
    indicatorEl.style.transform = 'translate3d(' + x + 'px, 0, 0) scaleX(' + aRect.width + ')';
    indicatorEl.style.opacity = '1';
  }

  function syncTopNavIndicator() {
    var topNav = document.getElementById('top-nav');
    if (!topNav) return;
    positionIndicator(
      topNav,
      topNav.querySelector('.top-nav-btn.is-active'),
      topNav.querySelector('.nav-indicator')
    );
  }

  function syncSegIndicators(root) {
    (root || document).querySelectorAll('.seg-tabs').forEach(function (seg) {
      positionIndicator(
        seg,
        seg.querySelector('.seg-tab.is-active'),
        seg.querySelector('.seg-indicator')
      );
    });
  }

  function switchTab(tabId) {
    if (!tabId) return;
    var panels = document.querySelectorAll('[data-role-panel]');
    if (!panels.length) return;

    var foundPanel = null;
    panels.forEach(function (panel) {
      var match = panel.getAttribute('data-role-panel') === tabId;
      panel.hidden = !match;
      if (match) foundPanel = panel;
    });

    document.querySelectorAll('.top-nav-btn[data-tab], .mobile-tab-btn[data-tab]').forEach(function (btn) {
      btn.classList.toggle('is-active', btn.getAttribute('data-tab') === tabId);
    });

    syncTopNavIndicator();

    if (foundPanel && window.htmx) {
      window.htmx.trigger(foundPanel, 'enviali:tab-shown');
      foundPanel.querySelectorAll('[data-lazy-load]').forEach(function (el) {
        window.htmx.trigger(el, 'enviali:tab-shown');
      });
    }

    syncSegIndicators(foundPanel || document);
    if (window.scrollY > 80) window.scrollTo(0, 0);
    setTimeout(updateEdgeBlur, 160);
  }

  function initOtpGroups(root) {
    (root || document).querySelectorAll('[data-otp-group]').forEach(function (group) {
      if (group.dataset.otpBound === '1') return;
      group.dataset.otpBound = '1';

      var boxes = Array.from(group.querySelectorAll('.otp-box'));
      var hidden = group.querySelector('input[type="hidden"][name="otp_pin"]');
      if (!boxes.length || !hidden) return;

      function syncHidden() {
        hidden.value = boxes.map(function (b) { return b.value.replace(/\D/g, ''); }).join('');
      }

      boxes.forEach(function (box, idx) {
        box.addEventListener('input', function (e) {
          var clean = e.target.value.replace(/\D/g, '');
          e.target.value = clean ? clean[0] : '';
          syncHidden();
          if (clean && idx < boxes.length - 1) boxes[idx + 1].focus();
        });

        box.addEventListener('keydown', function (e) {
          if (e.key === 'Backspace' && !box.value && idx > 0) {
            boxes[idx - 1].focus();
          }
        });

        box.addEventListener('paste', function (e) {
          var clip = (e.clipboardData || window.clipboardData).getData('text').replace(/\D/g, '');
          if (!clip) return;
          e.preventDefault();
          boxes.forEach(function (b, i) { b.value = clip[i] || ''; });
          syncHidden();
          var targetIdx = Math.min(clip.length, boxes.length) - 1;
          if (boxes[targetIdx]) boxes[targetIdx].focus();
        });
      });
    });
  }

  function syncAdminUserTiendaField(root) {
    var rolSel = (root || document).querySelector('#nu-rol');
    var tiendaWrap = (root || document).querySelector('#nu-tienda-wrap');
    if (!rolSel || !tiendaWrap) return;
    tiendaWrap.hidden = rolSel.value !== 'TIENDA';
  }

  function updateEdgeBlur() {
    var edgeBlur = document.getElementById('edge-blur');
    if (!edgeBlur) return;
    var scrollable = document.documentElement.scrollHeight - window.innerHeight;
    var atBottom = window.scrollY >= scrollable - 40;
    edgeBlur.classList.toggle('is-active', scrollable > 80 && !atBottom);
  }

  function initThemeToggle() {
    var btn = document.getElementById('theme-toggle');
    if (!btn) return;
    btn.addEventListener('click', function () {
      var current = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      var next = current === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      var meta = document.getElementById('meta-theme-color');
      if (meta) meta.setAttribute('content', next === 'dark' ? '#111110' : '#FAFAF7');
      try { localStorage.setItem('enviali-theme', next); } catch (_e) {}
    });
  }

  function initModal() {
    var modal = document.getElementById('login-modal');
    if (!modal) return;

    function openModal() {
      modal.classList.add('is-open');
      var emailInput = document.getElementById('login-email');
      if (emailInput) emailInput.focus();
    }

    function closeModal() {
      modal.classList.remove('is-open');
      var trigger = document.getElementById('open-login-btn');
      if (trigger) trigger.focus();
    }

    document.addEventListener('click', function (e) {
      if (e.target.closest('[data-open-login]')) {
        openModal();
        return;
      }
      if (e.target.closest('[data-close-login]') || e.target === modal) {
        closeModal();
        return;
      }
      var demoBtn = e.target.closest('[data-demo-email]');
      if (demoBtn) {
        var form = document.getElementById('login-form');
        var emailEl = document.getElementById('login-email');
        var passEl = document.getElementById('login-password');
        if (form && emailEl && passEl) {
          emailEl.value = demoBtn.getAttribute('data-demo-email') || '';
          passEl.value = demoBtn.getAttribute('data-demo-password') || '';
          if (typeof form.requestSubmit === 'function') form.requestSubmit();
          else form.submit();
        }
      }
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && modal.classList.contains('is-open')) {
        closeModal();
      }
    });
  }

  document.addEventListener('click', function (e) {
    var navBtn = e.target.closest('[data-tab]');
    if (navBtn) {
      switchTab(navBtn.getAttribute('data-tab'));
      return;
    }

    var jumpBtn = e.target.closest('[data-switch-tab]');
    if (jumpBtn) {
      switchTab(jumpBtn.getAttribute('data-switch-tab'));
      return;
    }

    var segTab = e.target.closest('.seg-tab');
    if (segTab) {
      var segGroup = segTab.closest('.seg-tabs');
      if (segGroup) {
        segGroup.querySelectorAll('.seg-tab').forEach(function (t) {
          t.classList.toggle('is-active', t === segTab);
        });
        positionIndicator(segGroup, segTab, segGroup.querySelector('.seg-indicator'));
        var hiddenId = segTab.getAttribute('data-filter-input');
        var val = segTab.getAttribute('data-filter-val');
        if (hiddenId && val !== null) {
          var hiddenInput = document.getElementById(hiddenId);
          if (hiddenInput) hiddenInput.value = val;
        }
      }
      return;
    }

    var masterRow = e.target.closest('[data-master-row]');
    if (masterRow) {
      var grid = document.getElementById('master-detail-grid');
      if (grid) grid.classList.add('is-mobile-detail');
      var list = masterRow.closest('.shipment-list');
      if (list) {
        list.querySelectorAll('[data-master-row]').forEach(function (r) {
          r.classList.toggle('is-selected', r === masterRow);
        });
      }
      return;
    }

    if (e.target.closest('[data-mobile-back]')) {
      var detailGrid = document.getElementById('master-detail-grid');
      if (detailGrid) detailGrid.classList.remove('is-mobile-detail');
      return;
    }

    var copyBtn = e.target.closest('[data-copy-text]');
    if (copyBtn) {
      var text = copyBtn.getAttribute('data-copy-text') || '';
      if (navigator.clipboard && text) {
        navigator.clipboard.writeText(text).catch(function () {});
      }
      if (!copyBtn.dataset.origLabel) copyBtn.dataset.origLabel = copyBtn.textContent.trim();
      copyBtn.classList.add('is-ok');
      copyBtn.textContent = 'Copiado';
      setTimeout(function () {
        copyBtn.classList.remove('is-ok');
        copyBtn.textContent = copyBtn.dataset.origLabel;
      }, 1400);
      return;
    }

    var sampleBtn = e.target.closest('[data-sample-track]');
    if (sampleBtn) {
      var trackInput = document.getElementById('public-track-input');
      if (trackInput) trackInput.value = sampleBtn.getAttribute('data-sample-track') || '';
    }
  });

  document.addEventListener('change', function (e) {
    if (e.target && e.target.id === 'nu-rol') {
      syncAdminUserTiendaField(document);
    }
  });

  document.body.addEventListener('htmx:afterSwap', function (e) {
    var target = e.detail && e.detail.target ? e.detail.target : document;
    initOtpGroups(target);
    syncSegIndicators(document);
    var disc = target.closest ? target.closest('.disclosure-panel[data-auto-disclosure]') : null;
    if (disc) disc.classList.add('is-open');
    setTimeout(updateEdgeBlur, 160);
  });

  window.addEventListener('scroll', updateEdgeBlur, { passive: true });
  window.addEventListener('resize', function () {
    syncTopNavIndicator();
    syncSegIndicators(document);
    updateEdgeBlur();
  }, { passive: true });

  document.addEventListener('DOMContentLoaded', function () {
    initThemeToggle();
    initModal();
    initOtpGroups(document);
    syncAdminUserTiendaField(document);
    requestAnimationFrame(function () {
      syncTopNavIndicator();
      syncSegIndicators(document);
      updateEdgeBlur();
    });
  });
})();
