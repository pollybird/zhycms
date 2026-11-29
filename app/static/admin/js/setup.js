/* 初始化向导：数据库类型切换、连接测试、提交防重复（v3.3.5） */
(function () {
  'use strict';

  var DEFAULT_PORTS = {
    mysql: 3306, postgresql: 5432, opengauss: 5432,
    kingbase: 54321, dm: 5236, polardb_pg: 5432
  };
  var REMOTE_TYPES = Object.keys(DEFAULT_PORTS);

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  var fields = document.getElementById('db-conn-fields');
  if (fields) {
    var required = ['db_host', 'db_name', 'db_user'];
    var portInput = fields.querySelector('input[name="db_port"]');

    function currentType() {
      var checked = document.querySelector('input[name="db_type"]:checked');
      return checked ? checked.value : 'sqlite';
    }

    function isDefaultPort(value) {
      return REMOTE_TYPES.some(function (t) {
        return String(value) === String(DEFAULT_PORTS[t]);
      });
    }

    function apply() {
      var type = currentType();
      var needConn = REMOTE_TYPES.indexOf(type) !== -1;
      fields.style.display = needConn ? 'block' : 'none';
      required.forEach(function (name) {
        var el = fields.querySelector('input[name="' + name + '"]');
        if (!el) { return; }
        if (needConn) { el.setAttribute('required', 'required'); }
        else { el.removeAttribute('required'); }
      });
      if (needConn && portInput && (!portInput.value || isDefaultPort(portInput.value))) {
        portInput.value = DEFAULT_PORTS[type];
      }
      if (!needConn && portInput && isDefaultPort(portInput.value)) {
        portInput.value = '';
      }
    }

    document.querySelectorAll('input[name="db_type"]').forEach(function (radio) {
      radio.addEventListener('change', apply);
    });
    apply();

    var testBtn = document.getElementById('db-test-btn');
    var testResult = document.getElementById('db-test-result');
    if (testBtn) {
      testBtn.addEventListener('click', function () {
        var form = document.getElementById('db-form');
        if (!form) { return; }
        testBtn.disabled = true;
        testResult.className = 'ml-2 small text-muted';
        testResult.textContent = '…';
        var data = new FormData(form);
        fetch(form.getAttribute('action').replace('/step/2', '/test-connection'), {
          method: 'POST',
          body: data,
          headers: { 'X-CSRF-Token': csrfToken() }
        }).then(function (r) { return r.json(); }).then(function (res) {
          testResult.className = 'ml-2 small ' + (res.ok ? 'text-success' : 'text-danger');
          testResult.textContent = res.message || '';
        }).catch(function () {
          testResult.className = 'ml-2 small text-danger';
          testResult.textContent = '连接测试请求失败';
        }).finally(function () {
          testBtn.disabled = false;
        });
      });
    }
  }

  var installBtn = document.getElementById('install-btn');
  var installForm = installBtn ? installBtn.form : null;
  if (installForm) {
    installForm.addEventListener('submit', function () {
      installBtn.disabled = true;
      installBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 正在安装…';
    });
  }
})();
