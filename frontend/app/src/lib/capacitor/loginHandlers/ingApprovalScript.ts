/**
 * ING waits for the approval in its mobile app with a long request that it neither retries nor
 * times out. Leaving Finanze to approve suspends the web view and cuts that request, which
 * freezes the page. This script repeats it when the web view is visible again or when it fails.
 */
export const ING_APPROVAL_SCRIPT = `
(function() {
  if (window.__finanzeIngApproval) return;
  window.__finanzeIngApproval = true;

  var APPROVAL_PATH = '/genoma_login/rest/getScaStatus';
  var ERRORS_HANDLED_BY_ING = [403, 409];
  var RETRY_DELAY = 1000;
  var MAX_FAILURES = 5;

  var pageFetch = window.fetch;
  var resumers = new Set();

  document.addEventListener('visibilitychange', function() {
    if (document.visibilityState === 'visible') {
      resumers.forEach(function(resume) { resume(); });
    }
  });

  function waitForApproval(request) {
    return new Promise(function(resolve, reject) {
      var failures = 0;
      var done = false;

      function finish(settle, value) {
        if (done) return;
        done = true;
        resumers.delete(resume);
        settle(value);
      }

      function onFailure(error) {
        if (done) return;
        failures += 1;
        if (failures > MAX_FAILURES) finish(reject, error);
        else setTimeout(send, RETRY_DELAY);
      }

      function send() {
        if (done) return;
        // Chromium queues identical requests behind the unanswered one unless the cache is skipped
        pageFetch(new Request(request.clone(), { cache: 'no-store' })).then(function(response) {
          if (response.ok || ERRORS_HANDLED_BY_ING.indexOf(response.status) !== -1) {
            finish(resolve, response);
          } else {
            onFailure(new TypeError('ING approval status failed: ' + response.status));
          }
        }, onFailure);
      }

      function resume() {
        failures = 0;
        send();
      }

      resumers.add(resume);
      send();
    });
  }

  window.fetch = function(input, init) {
    var url = input instanceof Request ? input.url : String(input);
    if (url.indexOf(APPROVAL_PATH) === -1) return pageFetch.apply(window, arguments);
    return waitForApproval(new Request(input, init));
  };
})();
`
