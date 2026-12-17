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
      var active = btn.getAttribute('data-tab') === tabId;
      btn.classList.toggle('is-active', active);
      if (active) btn.setAttribute('aria-current', 'page');
      else btn.removeAttribute('aria-current');
    });

    if (tabId !== 'admin-infra') {
      stopInfraAutoPoll();
    }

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
        var val = boxes.map(function (b) { return b.value.replace(/\D/g, ''); }).join('');
        hidden.value = val;
        boxes.forEach(function (b) {
          b.classList.toggle('is-filled', Boolean(b.value));
        });
        group.classList.toggle('is-ready', val.length === boxes.length);
        group.classList.remove('is-error');
      }

      var parentForm = group.closest('form');
      if (parentForm && parentForm.dataset.otpSubmitGuard !== '1') {
        parentForm.dataset.otpSubmitGuard = '1';
        parentForm.addEventListener('submit', function (e) {
          syncHidden();
          if (hidden.value.length !== boxes.length) {
            e.preventDefault();
            e.stopPropagation();
            group.classList.remove('is-error');
            void group.offsetWidth;
            group.classList.add('is-error');
            var firstEmpty = boxes.find(function (b) { return !b.value; }) || boxes[0];
            if (firstEmpty) firstEmpty.focus();
          }
        });
      }

      boxes.forEach(function (box, idx) {
        box.addEventListener('focus', function () {
          box.select();
        });

        box.addEventListener('input', function (e) {
          var clean = e.target.value.replace(/\D/g, '');
          e.target.value = clean ? clean[0] : '';
          syncHidden();
          if (clean && idx < boxes.length - 1) boxes[idx + 1].focus();
        });

        box.addEventListener('keydown', function (e) {
          if (e.key === 'Backspace' && !box.value && idx > 0) {
            boxes[idx - 1].focus();
          } else if (e.key === 'ArrowLeft' && idx > 0) {
            e.preventDefault();
            boxes[idx - 1].focus();
          } else if (e.key === 'ArrowRight' && idx < boxes.length - 1) {
            e.preventDefault();
            boxes[idx + 1].focus();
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
      if (!modal.classList.contains('is-open')) return;
      if (e.key === 'Escape') {
        closeModal();
        return;
      }
      if (e.key === 'Tab') {
        var focusables = Array.from(
          modal.querySelectorAll('button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])')
        ).filter(function (el) { return el.offsetParent !== null; });
        if (!focusables.length) return;
        var first = focusables[0];
        var last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    });
  }

  var infraPollTimer = null;

  function triggerInfraSlots() {
    if (!window.htmx || document.hidden) return;
    ['#admin-failover-slot', '#admin-cb-slot', '#admin-cache-slot', '#admin-registry-slot'].forEach(function (sel) {
      var el = document.querySelector(sel);
      if (el) window.htmx.trigger(el, 'enviali:tab-shown');
    });
  }

  function stopInfraAutoPoll() {
    if (infraPollTimer) {
      clearInterval(infraPollTimer);
      infraPollTimer = null;
    }
    var btn = document.getElementById('infra-autopoll-toggle');
    if (btn) {
      btn.classList.remove('is-active');
      btn.setAttribute('aria-pressed', 'false');
    }
  }

  function initInfraAutoPoll() {
    var btn = document.getElementById('infra-autopoll-toggle');
    if (!btn) return;
    btn.addEventListener('click', function () {
      if (infraPollTimer) {
        stopInfraAutoPoll();
      } else {
        btn.classList.add('is-active');
        btn.setAttribute('aria-pressed', 'true');
        triggerInfraSlots();
        infraPollTimer = setInterval(triggerInfraSlots, 5000);
      }
    });
  }

  function copyWithFallback(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () {
        legacyCopy(text);
      });
    }
    legacyCopy(text);
    return Promise.resolve();
  }

  function legacyCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (_e) {}
    document.body.removeChild(ta);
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
          var active = t === segTab;
          t.classList.toggle('is-active', active);
          t.setAttribute('aria-selected', active ? 'true' : 'false');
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
      if (text) copyWithFallback(text);
      if (!copyBtn.dataset.origLabel) copyBtn.dataset.origLabel = copyBtn.textContent.trim();
      copyBtn.classList.add('is-ok');
      copyBtn.textContent = 'Copiado';
      setTimeout(function () {
        copyBtn.classList.remove('is-ok');
        copyBtn.textContent = copyBtn.dataset.origLabel;
      }, 1400);
      return;
    }

    var driverFocusBtn = e.target.closest('[data-driver-focus]');
    if (driverFocusBtn) {
      var code = driverFocusBtn.getAttribute('data-driver-focus');
      if (code && window.EnvialiMap) {
        window.EnvialiMap.focusDriverStop(code);
        var mapCard = document.querySelector('#chofer-cards-slot [data-enviali-map]');
        if (mapCard && typeof mapCard.scrollIntoView === 'function') {
          mapCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      }
      return;
    }

    var sampleBtn = e.target.closest('[data-sample-track]');
    if (sampleBtn) {
      var trackInput = document.getElementById('public-track-input');
      if (trackInput) {
        trackInput.value = sampleBtn.getAttribute('data-sample-track') || '';
        var trackForm = trackInput.closest('form');
        if (trackForm) {
          if (typeof trackForm.requestSubmit === 'function') trackForm.requestSubmit();
          else trackForm.submit();
        }
      }
    }
  });

  document.addEventListener('change', function (e) {
    if (e.target && e.target.id === 'nu-rol') {
      syncAdminUserTiendaField(document);
    }
  });

  function resolveRequestControl(elt) {
    if (!elt) return null;
    if (elt.matches('button, .btn, .quiet-link')) return elt;
    if (elt.tagName === 'FORM') {
      return elt.querySelector('button[type="submit"], .btn-primary');
    }
    return null;
  }

  document.body.addEventListener('htmx:beforeRequest', function (e) {
    var ctrl = resolveRequestControl(e.detail && e.detail.elt);
    if (ctrl) {
      ctrl.classList.add('is-loading');
      ctrl.setAttribute('aria-busy', 'true');
      if (ctrl.tagName === 'BUTTON') ctrl.disabled = true;
    }
  });

  document.body.addEventListener('htmx:afterRequest', function (e) {
    var ctrl = resolveRequestControl(e.detail && e.detail.elt);
    if (ctrl) {
      ctrl.classList.remove('is-loading');
      ctrl.removeAttribute('aria-busy');
      if (ctrl.tagName === 'BUTTON') ctrl.disabled = false;
    }
  });

  document.body.addEventListener('htmx:afterSwap', function (e) {
    var target = e.detail && e.detail.target ? e.detail.target : document;
    initOtpGroups(target);
    syncSegIndicators(document);
    var disc = target.closest ? target.closest('.disclosure-panel[data-auto-disclosure]') : null;
    if (disc) disc.classList.add('is-open');
    if (target && /otp_invalido|4 dígitos/i.test(target.textContent || '')) {
      var scope = target.closest('.driver-card, .surface-card') || document;
      var otpGroup = scope.querySelector('[data-otp-group]');
      if (otpGroup) {
        otpGroup.classList.remove('is-error');
        void otpGroup.offsetWidth;
        otpGroup.classList.add('is-error');
        var firstBox = otpGroup.querySelector('.otp-box');
        if (firstBox) firstBox.focus();
      }
    }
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
    initInfraAutoPoll();
    initOtpGroups(document);
    syncAdminUserTiendaField(document);
    requestAnimationFrame(function () {
      syncTopNavIndicator();
      syncSegIndicators(document);
      updateEdgeBlur();
    });
  });
})();
