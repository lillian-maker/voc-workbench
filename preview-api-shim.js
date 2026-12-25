(function () {
  // 1. Pre-seed read-only preview session so external share visitors land directly inside the workbench
  try {
    if (!window.sessionStorage.getItem('cv_session')) {
      window.sessionStorage.setItem(
        'cv_session',
        JSON.stringify({
          token: 'preview_share_readonly_token',
          expires_at: '2030-01-01T00:00:00Z',
          role: 'boss',
        })
      );
    }
  } catch (_) {}

  var originalFetch = window.fetch.bind(window);
  var jsonPromises = {};
  var productCache = {};
  var reportCache = {};
  var localActions = null;
  var localReports = null;
  var localExpertAuth = null;

  function loadJson(path, fallback) {
    if (!jsonPromises[path]) {
      jsonPromises[path] = originalFetch(path)
        .then(function (r) {
          return r.ok ? r.json() : fallback;
        })
        .catch(function () {
          return fallback;
        });
    }
    return jsonPromises[path];
  }

  function loadMeta() {
    return loadJson('./mock-api/meta.json', {});
  }

  function loadOverview(win) {
    if (win === '30') return loadJson('./mock-api/overview_30.json', null);
    if (win === '90') return loadJson('./mock-api/overview_90.json', null);
    return loadJson('./mock-api/overview_all.json', {});
  }

  function loadProducts(win) {
    if (win === '30') return loadJson('./mock-api/products_30.json', null);
    if (win === '90') return loadJson('./mock-api/products_90.json', null);
    return loadJson('./mock-api/products.json', {});
  }

  function loadQuotes() {
    return loadJson('./mock-api/quotes.json', {});
  }

  function loadVoices() {
    return loadJson('./mock-api/voices.json', []);
  }

  function loadProduct(pid) {
    if (!productCache[pid]) {
      productCache[pid] = originalFetch('./mock-api/products/' + encodeURIComponent(pid) + '.json')
        .then(function (r) {
          return r.ok ? r.json() : null;
        })
        .catch(function () {
          return null;
        });
    }
    return productCache[pid];
  }

  function loadReport(rid) {
    if (localReports && localReports[rid]) {
      return Promise.resolve(localReports[rid]);
    }
    if (!reportCache[rid]) {
      reportCache[rid] = originalFetch('./mock-api/reports/' + encodeURIComponent(rid) + '.json')
        .then(function (r) {
          return r.ok ? r.json() : null;
        })
        .catch(function () {
          return null;
        });
    }
    return reportCache[rid];
  }

  function jsonRes(obj, status) {
    return new Response(JSON.stringify(obj), {
      status: status || 200,
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-Preview-Mock': '1' },
    });
  }

  function parseBody(init) {
    if (!init || !init.body) return {};
    try {
      return typeof init.body === 'string' ? JSON.parse(init.body) : {};
    } catch (_) {
      return {};
    }
  }

  function buildAggregations(items) {
    var total = items.length;
    var sent = { positive: 0, neutral: 0, negative: 0 };
    var domainMap = {};
    var countryMap = {};
    var themeMap = {};
    var ratingSum = 0;
    var ratingCnt = 0;
    for (var i = 0; i < items.length; i++) {
      var v = items[i];
      var s = String(v.sentiment || 'neutral').toLowerCase();
      if (sent[s] !== undefined) sent[s] += 1;
      var d = String(v.source_domain || v.domain || 'review');
      domainMap[d] = (domainMap[d] || 0) + 1;
      var c = String(v.country_code || v.site || 'US');
      countryMap[c] = (countryMap[c] || 0) + 1;
      var labels = v.themes || v.labels || [];
      if (Array.isArray(labels)) {
        for (var j = 0; j < labels.length; j++) {
          var t = labels[j];
          var name = typeof t === 'string' ? t : t.theme_name_cn || t.theme_name || t.theme_id;
          if (name) themeMap[name] = (themeMap[name] || 0) + 1;
        }
      }
      if (typeof v.rating === 'number' && v.rating > 0) {
        ratingSum += v.rating;
        ratingCnt += 1;
      }
    }
    var toList = function (m, kName) {
      return Object.keys(m)
        .map(function (k) {
          var o = { count: m[k], share_pct: total ? Math.round((m[k] * 1000) / total) / 10 : 0 };
          o[kName] = k;
          return o;
        })
        .sort(function (a, b) {
          return b.count - a.count;
        });
    };
    return {
      total_matched: total,
      avg_rating: ratingCnt ? Math.round((ratingSum / ratingCnt) * 100) / 100 : null,
      sentiment_counts: sent,
      by_domain: toList(domainMap, 'domain'),
      by_country: toList(countryMap, 'country_code'),
      top_themes: toList(themeMap, 'theme_name_cn').slice(0, 8),
    };
  }

  function filterVoicesList(voices, body) {
    var kw = String(body.keyword || '').trim().toLowerCase();
    var question = String(body.question || '').trim().toLowerCase();
    var scope = String(body.product_scope || 'all').toLowerCase();
    var sent = body.sentiment && body.sentiment !== 'ALL' ? String(body.sentiment).toLowerCase() : '';
    var dom = body.source_domain && body.source_domain !== 'ALL' ? String(body.source_domain).toLowerCase() : '';
    var ctry = body.country && body.country !== 'ALL' ? String(body.country).toUpperCase() : '';
    var rating = body.rating && body.rating !== 'ALL' ? Number(body.rating) : 0;
    var includeVine = Boolean(body.include_vine);
    var themeId = body.theme_id ? String(body.theme_id) : '';
    var winDays = body.window_days ? Number(body.window_days) : 0;
    var cutoffIso = '';
    if (winDays > 0 && Array.isArray(voices) && voices.length > 0) {
      var maxDateStr = '';
      for (var mi = 0; mi < voices.length; mi++) {
        var md = String(voices[mi].occurred_at || '').slice(0, 10);
        if (md && md > maxDateStr) maxDateStr = md;
      }
      if (maxDateStr) {
        var maxMs = Date.parse(maxDateStr + 'T00:00:00Z');
        if (!isNaN(maxMs)) {
          cutoffIso = new Date(maxMs - winDays * 86400000).toISOString().slice(0, 10);
        }
      }
    }
    var matchTerm = kw || (question && question.length <= 16 && !/本品|全部|原话|差评|好评|对比|最近/.test(question) ? question : '');

    return voices.filter(function (v) {
      if (!includeVine && v.is_vine) return false;
      var isOwn = v.is_own === true || String(v.product_id || '').indexOf('prod_own') === 0;
      if (scope === 'own' && !isOwn) return false;
      if (scope === 'competitor' && isOwn) return false;
      if (cutoffIso) {
        var od = String(v.occurred_at || '').slice(0, 10);
        if (od && od < cutoffIso) return false;
      }
      if (sent && String(v.sentiment || '').toLowerCase() !== sent) return false;
      if (dom) {
        var vd = String(v.source_domain || v.domain || '').toLowerCase();
        var isPriv = vd === 'ticket' || vd === 'service_ticket' || vd === 'return' || vd === 'zendesk' || vd === 'email' || vd === 'amazon_message';
        if ((dom === 'public' || dom === 'review') && isPriv) return false;
        if (dom === 'review' && vd !== 'review') return false;
        if ((dom === 'private' || dom === 'private_all') && !isPriv) return false;
        if (dom !== 'public' && dom !== 'private' && dom !== 'private_all' && dom !== 'review' && vd !== dom) return false;
      }
      if (ctry && String(v.country_code || v.site || '').toUpperCase() !== ctry) return false;
      if (rating > 0 && Number(v.rating || 0) !== rating) return false;
      if (themeId) {
        var labs = v.themes || v.labels || [];
        var hasT = false;
        for (var i = 0; i < labs.length; i++) {
          var l = labs[i];
          if ((typeof l === 'string' && l === themeId) || (l && l.theme_id === themeId)) {
            hasT = true;
            break;
          }
        }
        if (!hasT) return false;
      }
      if (matchTerm) {
        var hay = [v.translated_text_zh, v.text_zh, v.excerpt_zh, v.text, v.raw_text, v.title, v.theme_name_cn]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (hay.indexOf(matchTerm) === -1) return false;
      }
      return true;
    });
  }

  window.fetch = function (input, init) {
    var rawUrl = typeof input === 'string' ? input : (input && input.url) || '';
    var u;
    try {
      u = new URL(rawUrl, window.location.origin);
    } catch (_) {
      return originalFetch(input, init);
    }
    if (u.pathname.indexOf('/api/v1/') !== 0) {
      return originalFetch(input, init);
    }

    var method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    var p = u.pathname;
    var qs = u.searchParams;

    // Auth / events
    if (p === '/api/v1/auth/exchange') {
      return Promise.resolve(jsonRes({ token: 'preview_share_readonly_token', expires_at: '2030-01-01T00:00:00Z', role: 'boss' }));
    }
    if (p === '/api/v1/workbench/events') {
      return Promise.resolve(jsonRes({ ok: true }));
    }

    if (p === '/api/v1/workbench/overview') {
      var win = qs.get('window_days');
      var fCountry = qs.get('country') || '';
      var fDomain = qs.get('source_domain') || '';
      var fVine = qs.get('include_vine') === 'true';
      return loadOverview(win).then(function (ov) {
        var baseOv = ov || null;
        var ensureOv = baseOv ? Promise.resolve(baseOv) : loadOverview('');
        return ensureOv.then(function (data) {
          if (!fCountry && !fDomain) return jsonRes(data);
          return loadVoices().then(function (voices) {
            var matched = filterVoicesList(voices, {
              product_scope: 'own',
              country: fCountry,
              source_domain: fDomain,
              window_days: win,
              include_vine: fVine,
            });
            if (matched.length === 0) {
              var emptyOv = JSON.parse(JSON.stringify(data || {}));
              emptyOv.findings = [];
              emptyOv.own_review_voices_count = 0;
              emptyOv.own_countable_voices_count = 0;
              emptyOv.own_sample_breakdown = { public_review: 0, labeled_countable: 0 };
              emptyOv.kpi_pulse = {
                own_avg_rating: null,
                own_health_score: null,
                own_nps_estimate: null,
                competitor_nps_median: null,
                own_rated_samples: 0,
              };
              return jsonRes(emptyOv);
            }
            return jsonRes(data);
          });
        });
      });
    }

    if (p === '/api/v1/workbench/findings') {
      return loadOverview(qs.get('window_days')).then(function (ov) {
        return jsonRes({
          primary_product_id: (ov && ov.primary_product_id) || 'prod_own_bs03',
          min_samples: 3,
          findings: (ov && ov.findings) || [],
        });
      });
    }

    if (p === '/api/v1/workbench/products') {
      var pwin = qs.get('window_days');
      var pCountry = qs.get('country') || '';
      var pDomain = qs.get('source_domain') || '';
      var pVine = qs.get('include_vine') === 'true';
      return loadProducts(pwin).then(function (pr) {
        var ensurePr = pr ? Promise.resolve(pr) : loadProducts('');
        return ensurePr.then(function (data) {
          if (!pCountry && !pDomain) return jsonRes(data);
          return loadVoices().then(function (voices) {
            var matched = filterVoicesList(voices, {
              product_scope: 'own',
              country: pCountry,
              source_domain: pDomain,
              window_days: pwin,
              include_vine: pVine,
            });
            if (matched.length === 0) {
              var emptyPr = JSON.parse(JSON.stringify(data || {}));
              var zeroProd = function (item) {
                return Object.assign({}, item, {
                  samples: 0,
                  avg_rating: null,
                  health_score: null,
                  health_rank: null,
                  nps_estimate: null,
                  rated_samples: 0,
                  public_review_countable_samples: 0,
                  countable_samples: 0,
                  safety_alerts: 0,
                });
              };
              if (Array.isArray(emptyPr.own_products)) {
                emptyPr.own_products = emptyPr.own_products.map(zeroProd);
              }
              if (Array.isArray(emptyPr.competitor_products)) {
                emptyPr.competitor_products = emptyPr.competitor_products.map(zeroProd);
              }
              return jsonRes(emptyPr);
            }
            return jsonRes(data);
          });
        });
      });
    }

    var prodMatch = p.match(/^\/api\/v1\/workbench\/products\/([^/]+)$/);
    if (prodMatch) {
      return loadProduct(decodeURIComponent(prodMatch[1])).then(function (det) {
        return jsonRes(det || { error: 'Not found' }, det ? 200 : 404);
      });
    }

    return loadMeta().then(function (core) {
      if (p === '/api/v1/workbench/findings/quotes') {
        var pid = qs.get('product_id') || 'prod_own_bs03';
        var tid = qs.get('theme_id') || '';
        var sent = qs.get('sentiment') || '';
        var page = Number(qs.get('page') || 1);
        var pageSize = Number(qs.get('page_size') || 20);
        return loadQuotes().then(function (qmap) {
          var key = pid + '|' + tid + '|' + sent;
          if (page === 1 && qmap[key]) return jsonRes(qmap[key]);
          if (page === 1 && qmap[pid + '|' + tid + '|']) return jsonRes(qmap[pid + '|' + tid + '|']);
          return loadVoices().then(function (voices) {
            var filtered = filterVoicesList(voices, { theme_id: tid, sentiment: sent, product_scope: 'own', include_vine: qs.get('include_vine') === 'true' });
            var start = (page - 1) * pageSize;
            var slice = filtered.slice(start, start + pageSize);
            return jsonRes({
              total: filtered.length,
              page: page,
              page_size: pageSize,
              total_pages: Math.max(1, Math.ceil(filtered.length / pageSize)),
              quotes: slice,
            });
          });
        });
      }

      if (p === '/api/v1/workbench/actions' && method === 'GET') {
        if (!localActions) localActions = JSON.parse(JSON.stringify(core.actions));
        var aid = qs.get('action_id');
        if (aid && Array.isArray(localActions.actions)) {
          return jsonRes({
            actions: localActions.actions.filter(function (a) {
              return a.action_id === aid;
            }),
            summary: localActions.summary,
          });
        }
        return jsonRes(localActions);
      }

      if (p === '/api/v1/workbench/actions/handoff' && method === 'POST') {
        var hbody = parseBody(init);
        if (!localActions) localActions = JSON.parse(JSON.stringify(core.actions));
        var newId = 'act_preview_' + Date.now();
        var item = {
          action_id: newId,
          title: hbody.title || '预览交接任务',
          theme_id: hbody.theme_id || null,
          product_id: hbody.product_id || 'prod_own_bs03',
          expert_role: hbody.expert_role || '安界 · 产品合规与隐私',
          status: 'waiting_expert',
          status_cn: '待专家接单（预览态）',
          created_at: new Date().toISOString(),
          note: hbody.note || '',
        };
        if (Array.isArray(localActions.actions)) localActions.actions.unshift(item);
        return jsonRes({ ok: true, action_id: newId, action: item, preview_readonly: true });
      }

      var actSub = p.match(/^\/api\/v1\/workbench\/actions\/([^/]+)\/(note|status|retest)$/);
      if (actSub && method === 'POST') {
        return jsonRes({ ok: true, action_id: decodeURIComponent(actSub[1]), status: 'updated', preview_readonly: true });
      }

      if (p === '/api/v1/workbench/reports/templates') {
        return jsonRes(core.report_templates);
      }

      if (p === '/api/v1/workbench/reports' && method === 'GET') {
        return jsonRes(core.reports);
      }

      if (p === '/api/v1/workbench/reports/generate' && method === 'POST') {
        var gbody = parseBody(init);
        var rid = 'rpt_preview_' + Date.now();
        if (!localReports) localReports = {};
        var firstRid = core.reports.reports && core.reports.reports[0] && core.reports.reports[0].report_id;
        return loadReport(firstRid || '').then(function (tpl) {
          var copy = tpl ? JSON.parse(JSON.stringify(tpl)) : { report_id: rid, title: '预览生成报告' };
          copy.report_id = rid;
          copy.title = (gbody.title || copy.title || '客户声音专题报告') + '（预览）';
          localReports[rid] = copy;
          if (core.reports && Array.isArray(core.reports.reports)) {
            core.reports.reports.unshift({
              report_id: rid,
              title: copy.title,
              template_code: gbody.template_code || 1,
              status: 'completed',
              created_at: new Date().toISOString(),
            });
          }
          return jsonRes({ ok: true, report_id: rid, report: copy, preview_readonly: true });
        });
      }

      var rptAppeal = p.match(/^\/api\/v1\/workbench\/reports\/([^/]+)\/appeal$/);
      if (rptAppeal && method === 'POST') {
        return jsonRes({ ok: true, report_id: decodeURIComponent(rptAppeal[1]), preview_readonly: true });
      }

      var rptMatch = p.match(/^\/api\/v1\/workbench\/reports\/([^/]+)$/);
      if (rptMatch) {
        return loadReport(decodeURIComponent(rptMatch[1])).then(function (det) {
          return jsonRes(det || { error: 'Not found' }, det ? 200 : 404);
        });
      }

      if (p === '/api/v1/workbench/query/quota') {
        return jsonRes(core.query_quota || { query_count: 1, daily_limit: 200, remaining: 199 });
      }

      if (p === '/api/v1/workbench/query' && method === 'POST') {
        var qbody = parseBody(init);
        var noFilters =
          (!qbody.sentiment || qbody.sentiment === 'ALL') &&
          (!qbody.source_domain || qbody.source_domain === 'ALL') &&
          (!qbody.country || qbody.country === 'ALL') &&
          (!qbody.rating || qbody.rating === 'ALL') &&
          !qbody.keyword &&
          !qbody.theme_id &&
          !qbody.include_vine &&
          (!qbody.page || qbody.page === 1);
        var qtxt = String(qbody.question || '').trim();
        if (noFilters && !qtxt && qbody.product_scope === 'own' && core.default_query_own) {
          return jsonRes(core.default_query_own);
        }
        if (noFilters && !qtxt && (!qbody.product_scope || qbody.product_scope === 'all') && core.default_query_all) {
          return jsonRes(core.default_query_all);
        }
        if ((qtxt === '异味' || qbody.keyword === '异味') && (!qbody.sentiment || qbody.sentiment === 'ALL') && core.query_odor) {
          return jsonRes(core.query_odor);
        }
        return loadVoices().then(function (voices) {
          var matched = filterVoicesList(voices, qbody);
          var page = Math.max(1, Number(qbody.page || 1));
          var pageSize = Math.max(1, Math.min(200, Number(qbody.page_size || 50)));
          var start = (page - 1) * pageSize;
          var slice = matched.slice(start, start + pageSize);
          return jsonRes({
            quota: { query_count: 2, daily_limit: 200, remaining: 198 },
            total_returned: slice.length,
            total_matched: matched.length,
            page: page,
            page_size: pageSize,
            total_pages: Math.max(1, Math.ceil(matched.length / pageSize)),
            has_more: start + pageSize < matched.length,
            aggregations: buildAggregations(matched),
            quotes: slice,
          });
        });
      }

      if (p === '/api/v1/workbench/filters') return jsonRes(core.filters);
      if (p === '/api/v1/workbench/themes') {
        return jsonRes(qs.get('product_scope') === 'own' ? (core.themes_own || core.themes_all) : core.themes_all);
      }
      if (p === '/api/v1/workbench/connections') return jsonRes(core.connections);
      if (p === '/api/v1/workbench/uploads') return jsonRes(method === 'POST' ? { ok: true, preview_readonly: true } : core.uploads);
      if (p === '/api/v1/workbench/expert-auth') {
        if (method === 'PUT') {
          localExpertAuth = Object.assign({}, core.expert_auth, parseBody(init));
          return jsonRes(localExpertAuth);
        }
        return jsonRes(localExpertAuth || core.expert_auth);
      }
      if (p === '/api/v1/workbench/onboarding') return jsonRes(core.onboarding);
      if (p === '/api/v1/workbench/billing') return jsonRes(core.billing);
      if (p === '/api/v1/workbench/freshness/refresh' || p === '/api/v1/workbench/labels/correct') {
        return jsonRes({ ok: true, preview_readonly: true });
      }
      if (p.indexOf('/api/v1/workbench/connections/') === 0 || p.indexOf('/api/v1/workbench/onboarding/') === 0 || p.indexOf('/api/v1/workbench/uploads/') === 0) {
        return jsonRes({ ok: true, preview_readonly: true });
      }

      return jsonRes({ ok: true, preview_readonly: true });
    });
  };

  // 2. Optional Logo Live-Review Switcher (ONLY shown when URL contains ?review=logo)
  function getLogoReviewParams() {
    var search = window.location.search || '';
    var hashQueryIdx = (window.location.hash || '').indexOf('?');
    var hashSearch = hashQueryIdx >= 0 ? window.location.hash.slice(hashQueryIdx) : '';
    var p1 = new URLSearchParams(search);
    var p2 = new URLSearchParams(hashSearch);
    return {
      active: p1.get('review') === 'logo' || p2.get('review') === 'logo',
      variant: (p2.get('logo') || p1.get('logo') || 'a').toLowerCase(),
    };
  }

  var LOGO_FILES = {
    a: { label: 'A 回响声腔', file: './brand/sage-voc-mark.svg' },
    b: { label: 'B 声浪折带', file: './brand/sage-voc-concept-b.svg' },
    c: { label: 'C 声翼折带', file: './brand/sage-voc-concept-c.svg' },
  };
  var svgMarkupCache = {};

  function applyLogoVariant(key) {
    var spec = LOGO_FILES[key] || LOGO_FILES.a;
    var apply = function (markup) {
      var btn = document.querySelector('[data-testid="topnav-sage-logo-btn"]');
      if (!btn) return;
      var parsed = new DOMParser().parseFromString(markup, 'image/svg+xml').documentElement;
      parsed.setAttribute('width', '36');
      parsed.setAttribute('height', '36');
      parsed.setAttribute('aria-hidden', 'true');
      parsed.setAttribute('class', 'os-logo-mark-svg');
      parsed.setAttribute('data-testid', 'topnav-sage-logo');
      btn.innerHTML = '';
      btn.appendChild(document.importNode(parsed, true));
    };
    if (svgMarkupCache[key]) {
      apply(svgMarkupCache[key]);
      return;
    }
    originalFetch(spec.file)
      .then(function (r) {
        return r.text();
      })
      .then(function (txt) {
        svgMarkupCache[key] = txt;
        apply(txt);
      })
      .catch(function () {});
  }

  function mountLogoReviewDock() {
    var info = getLogoReviewParams();
    if (!info.active) return;
    if (document.getElementById('sage-logo-review-dock')) return;

    var current = LOGO_FILES[info.variant] ? info.variant : 'a';
    var dock = document.createElement('div');
    dock.id = 'sage-logo-review-dock';
    dock.style.cssText =
      'position:fixed;right:20px;bottom:20px;z-index:9999;display:inline-flex;align-items:center;gap:4px;' +
      'padding:5px;border-radius:9999px;background:rgba(255,255,255,0.94);backdrop-filter:blur(14px);' +
      'border:1px solid rgba(57,99,151,0.22);box-shadow:0 12px 32px -8px rgba(15,23,42,0.18);' +
      'font-family:Inter,"PingFang SC",sans-serif;font-size:12px;';

    var buttons = {};
    function setActive(k) {
      current = k;
      Object.keys(buttons).forEach(function (id) {
        var b = buttons[id];
        if (id === k) {
          b.style.background = '#396397';
          b.style.color = '#FFFFFF';
          b.style.fontWeight = '600';
        } else {
          b.style.background = 'transparent';
          b.style.color = '#4D5966';
          b.style.fontWeight = '500';
        }
      });
      applyLogoVariant(k);
    }

    ['a', 'b', 'c'].forEach(function (k) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = LOGO_FILES[k].label;
      btn.style.cssText =
        'border:none;border-radius:9999px;padding:6px 12px;cursor:pointer;font-size:12px;' +
        'transition:background-color 150ms ease,color 150ms ease;white-space:nowrap;';
      btn.addEventListener('click', function () {
        setActive(k);
      });
      buttons[k] = btn;
      dock.appendChild(btn);
    });

    var sep = document.createElement('span');
    sep.style.cssText = 'width:1px;height:16px;background:rgba(15,23,42,0.12);margin:0 4px;';
    dock.appendChild(sep);

    var back = document.createElement('a');
    back.href = '/logo.html';
    back.textContent = '展板 ↗';
    back.style.cssText = 'padding:6px 10px;color:#2B4C78;text-decoration:none;font-weight:500;white-space:nowrap;';
    dock.appendChild(back);

    document.body.appendChild(dock);
    setActive(current);

    var obs = new MutationObserver(function () {
      var btn = document.querySelector('[data-testid="topnav-sage-logo-btn"]');
      if (btn && !btn.getAttribute('data-logo-patched')) {
        btn.setAttribute('data-logo-patched', '1');
        applyLogoVariant(current);
      }
    });
    obs.observe(document.body, { childList: true, subtree: true });
    setTimeout(function () {
      applyLogoVariant(current);
    }, 350);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountLogoReviewDock);
  } else {
    mountLogoReviewDock();
  }
  window.addEventListener('hashchange', function () {
    var info = getLogoReviewParams();
    if (info.active) {
      mountLogoReviewDock();
      setTimeout(function () {
        applyLogoVariant(info.variant);
      }, 150);
    }
  });
})();
