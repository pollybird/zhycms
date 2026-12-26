/*!
 * ZhyCMS jQuery 4 最小兼容补丁（v3.4.0 M0）
 *
 * jquery-migrate 4.0.2 已恢复大部分 3.x 弃用 API，这里只补 migrate 未覆盖的
 * 少量符号（静态工具函数 trim/isArray/isFunction/isWindow/parseJSON/nodeName/
 * camelCase，实例方法 size/andSelf/bind/unbind/delegate/undelegate）。
 * 全部按「存在性检查后再定义」处理，不覆盖 jQuery 4 原生实现；新代码禁止
 * 使用这些 API（由静态门禁拦截）。
 */
(function () {
  'use strict';

  var $ = window.jQuery;
  if (!$) {
    return;
  }

  function defineStatic(name, fn) {
    if (typeof $[name] !== 'function') {
      $[name] = fn;
    }
  }

  function defineFn(name, fn) {
    if (typeof $.fn[name] !== 'function') {
      $.fn[name] = fn;
    }
  }

  // ---------- 静态工具函数 ----------
  defineStatic('trim', function (text) {
    return text == null ? '' : String(text).trim();
  });
  defineStatic('isArray', Array.isArray);
  defineStatic('isFunction', function (obj) {
    return typeof obj === 'function';
  });
  defineStatic('isWindow', function (obj) {
    return obj != null && obj === obj.window;
  });
  defineStatic('parseJSON', function (data) {
    return JSON.parse(data);
  });
  defineStatic('nodeName', function (elem, name) {
    return elem.nodeName && elem.nodeName.toLowerCase() === name.toLowerCase();
  });
  defineStatic('camelCase', function (text) {
    return String(text).replace(/^-ms-/, 'ms-').replace(/-([a-z])/g, function (_, c) {
      return c.toUpperCase();
    });
  });

  // ---------- 实例方法 ----------
  defineFn('size', function () {
    return this.length;
  });
  defineFn('andSelf', function () {
    return this.add(this.prevObject || []);
  });

  ['bind', 'unbind', 'delegate', 'undelegate'].forEach(function (name) {
    if (typeof $.fn[name] === 'function') {
      return;
    }
    $.fn[name] = function () {
      if (name === 'bind') {
        return this.on.apply(this, arguments);
      }
      if (name === 'unbind') {
        return this.off.apply(this, arguments);
      }
      if (name === 'delegate') {
        return this.on.apply(this, arguments);
      }
      return this.off.apply(this, arguments);
    };
  });
})();
