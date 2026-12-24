/*!
 * ZhyCMS BS4 → BS5 JS 兼容桥（v3.4.0 M0）
 *
 * 两层能力（见 .trae/documents/v3.4.0-前端技术栈升级方案.md §5.2）：
 *   1. 属性改写：data-toggle/target/dismiss/parent/ride/slide/slides/interval
 *      → data-bs-*，覆盖初始 DOM 与 MutationObserver 新增节点；
 *   2. jQuery 插件桥：为 $.fn 补齐 modal/tooltip/popover/dropdown/collapse/
 *      tab/carousel/toast/alert/button，内部调用 BS5 原生 API。
 *
 * 仅应在 modern 栈加载；未检测到 Bootstrap 5 时不初始化（防止双重绑定）。
 */
(function () {
  'use strict';

  var bs = window.bootstrap;
  if (!bs || !bs.Modal) {
    return;
  }

  var ATTR_MAP = {
    'data-toggle': 'data-bs-toggle',
    'data-target': 'data-bs-target',
    'data-dismiss': 'data-bs-dismiss',
    'data-parent': 'data-bs-parent',
    'data-ride': 'data-bs-ride',
    'data-slide': 'data-bs-slide',
    'data-slides': 'data-bs-slides',
    'data-interval': 'data-bs-interval',
    'data-content': 'data-bs-content',
    'data-placement': 'data-bs-placement',
    'data-trigger': 'data-bs-trigger',
    'data-container': 'data-bs-container',
    'data-offset': 'data-bs-offset'
  };

  function rewriteElementShallow(el) {
    Object.keys(ATTR_MAP).forEach(function (from) {
      if (el.hasAttribute(from) && !el.hasAttribute(ATTR_MAP[from])) {
        el.setAttribute(ATTR_MAP[from], el.getAttribute(from));
      }
    });
  }

  function rewriteTree(root) {
    if (!root || root.nodeType !== 1) {
      return;
    }
    rewriteElementShallow(root);
    var nodes = root.querySelectorAll('[data-toggle],[data-target],[data-dismiss],[data-parent],[data-ride],[data-slide],[data-slides],[data-interval],[data-placement],[data-trigger],[data-container],[data-offset]');
    for (var i = 0; i < nodes.length; i++) {
      rewriteElementShallow(nodes[i]);
    }
  }

  function startObserver() {
    if (typeof MutationObserver === 'undefined') {
      return;
    }
    var observer = new MutationObserver(function (mutations) {
      mutations.forEach(function (m) {
        if (m.type === 'attributes' && m.target && ATTR_MAP[m.attributeName]) {
          rewriteElementShallow(m.target);
        }
        for (var i = 0; i < m.addedNodes.length; i++) {
          rewriteTree(m.addedNodes[i]);
        }
      });
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: Object.keys(ATTR_MAP)
    });
  }

  // ---------- jQuery 插件桥 ----------
  var PLUGIN_MAP = {
    modal: 'Modal',
    tooltip: 'Tooltip',
    popover: 'Popover',
    dropdown: 'Dropdown',
    collapse: 'Collapse',
    tab: 'Tab',
    carousel: 'Carousel',
    toast: 'Toast',
    alert: 'Alert',
    button: 'Button'
  };

  function installJQueryBridge($) {
    Object.keys(PLUGIN_MAP).forEach(function (name) {
      var Ctor = bs[PLUGIN_MAP[name]];
      if (!Ctor || $.fn[name]) {
        return;
      }
      $.fn[name] = function (option) {
        return this.each(function () {
          var inst = Ctor.getOrCreateInstance(this, typeof option === 'object' ? option : {});
          if (typeof option === 'string' && typeof inst[option] === 'function') {
            inst[option]();
          }
        });
      };
    });
  }

  function boot() {
    rewriteTree(document.body);
    startObserver();
    if (window.jQuery) {
      installJQueryBridge(window.jQuery);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
