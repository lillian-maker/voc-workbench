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
  var ACTIONS_STORAGE_KEY = 'sage_preview_actions_v1';

  var DOMAIN_LABEL_MAP = {
    review: '公开评论',
    social: '社区讨论',
    qa: '公开问答',
    service_ticket: '客服工单',
    ticket: '客服工单',
    return: '退货反馈',
    buyer_message: '买家消息',
    seller_feedback: '店铺反馈',
    fulfillment: '物流履约',
  };

  function saveLocalActions() {
    if (!localActions) return;
    try {
      window.localStorage.setItem(ACTIONS_STORAGE_KEY, JSON.stringify(localActions));
    } catch (_) {}
  }

  function getOrInitActions(core) {
    if (localActions) return localActions;
    var base =
      core && core.actions
        ? JSON.parse(JSON.stringify(core.actions))
        : { total_actions: 0, relapsed_count: 0, actions: [] };
    try {
      var raw = window.localStorage.getItem(ACTIONS_STORAGE_KEY);
      if (raw) {
        var saved = JSON.parse(raw);
        if (saved && Array.isArray(saved.actions)) {
          var seen = {};
          for (var i = 0; i < saved.actions.length; i++) {
            var sa = saved.actions[i];
            if (sa && sa.action_id) seen[sa.action_id] = true;
          }
          var baseList = Array.isArray(base.actions) ? base.actions : [];
          for (var j = 0; j < baseList.length; j++) {
            var ba = baseList[j];
            if (ba && ba.action_id && !seen[ba.action_id]) {
              saved.actions.push(ba);
            }
          }
          if (!saved.attribution && base.attribution) saved.attribution = base.attribution;
          if (!saved.selected_action_attribution) {
            saved.selected_action_attribution =
              (saved.actions[0] && saved.actions[0].action_attribution) ||
              base.selected_action_attribution ||
              null;
          }
          saved.total_actions = saved.actions.length;
          saved.relapsed_count = saved.actions.filter(function (a) {
            return a && a.is_relapsed;
          }).length;
          localActions = saved;
          return localActions;
        }
      }
    } catch (_) {}
    localActions = base;
    saveLocalActions();
    return localActions;
  }

  function formatShortStamp(dateObj) {
    var pad = function (n) {
      return n < 10 ? '0' + n : '' + n;
    };
    return (
      pad(dateObj.getMonth() + 1) +
      '-' +
      pad(dateObj.getDate()) +
      ' ' +
      pad(dateObj.getHours()) +
      ':' +
      pad(dateObj.getMinutes())
    );
  }

  function applyActionsOverlayToOverview(ov, acts) {
    if (!ov || !acts || !Array.isArray(acts.actions)) return ov;
    var copy = JSON.parse(JSON.stringify(ov));
    var list = acts.actions;
    if (Array.isArray(copy.findings)) {
      for (var i = 0; i < copy.findings.length; i++) {
        var f = copy.findings[i];
        var fIsOpp = f.layer === 'opportunity';
        var matched = null;
        for (var j = 0; j < list.length; j++) {
          var a = list[j];
          if (!a) continue;
          var aIsOpp = a.item_type === 'action';
          if (a.product_id === f.product_id && a.theme_id === f.theme_id && aIsOpp === fIsOpp) {
            matched = a;
            break;
          }
        }
        if (matched) {
          f.active_action = {
            action_id: matched.action_id,
            status: matched.status,
            status_cn: matched.status_cn,
            created_at: matched.created_at,
            launched_at: matched.launched_at || null,
            title: matched.title,
          };
          f.action_status_cn = matched.status_cn;
          f.handoff_state =
            matched.status === 'improved' || matched.status === 'closed'
              ? 'closed_improved'
              : 'in_progress';
          f.workflow_step =
            matched.status === 'improved' || matched.status === 'closed' ? 4 : 3;
          f.cause_confirmed = true;
        }
      }
    }
    var activeCnt = 0;
    var launchedCnt = 0;
    var improvedCnt = 0;
    var relapsedCnt = 0;
    for (var k = 0; k < list.length; k++) {
      var act = list[k];
      if (!act) continue;
      if (act.status === 'pending_handoff' || act.status === 'app_in_progress') activeCnt += 1;
      else if (act.status === 'launched_waiting') launchedCnt += 1;
      else if (act.status === 'improved') improvedCnt += 1;
      if (act.is_relapsed) relapsedCnt += 1;
    }
    copy.open_action_items = activeCnt + launchedCnt;
    if (copy.kpi_pulse) {
      copy.kpi_pulse.active_actions_count = activeCnt + launchedCnt;
      copy.kpi_pulse.launched_actions_count = launchedCnt;
      copy.kpi_pulse.improved_actions_count = improvedCnt;
      copy.kpi_pulse.relapsed_actions_count = relapsedCnt;
      copy.kpi_pulse.total_actions_count = list.length;
    }
    return copy;
  }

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
    var themeBucketMap = {};
    var p0Count = 0;
    var ratedCount = 0;
    var unratedCount = 0;
    var ratingSum = 0;
    for (var i = 0; i < items.length; i++) {
      var v = items[i];
      var s = String(v.sentiment || 'neutral').toLowerCase();
      if (sent[s] !== undefined) sent[s] += 1;
      if (v.is_safety) p0Count += 1;
      var d = String(v.source_domain || v.domain || 'review');
      domainMap[d] = (domainMap[d] || 0) + 1;
      var c = String(v.country_code || v.site || '');
      if (c) countryMap[c] = (countryMap[c] || 0) + 1;
      if (v.theme_id || v.theme_name) {
        var tid = v.theme_id || '__unlabeled__';
        var tname = v.theme_name || v.theme_name_cn || v.neutral_theme_name || tid;
        themeMap[tname] = (themeMap[tname] || 0) + 1;
        if (!themeBucketMap[tid]) {
          themeBucketMap[tid] = {
            theme_id: tid,
            theme_name: tname,
            name_cn: tname,
            neutral_label: v.neutral_theme_name || tname,
            count: 0,
            negative_count: 0,
            positive_count: 0,
            is_safety: Boolean(v.is_safety),
          };
        }
        themeBucketMap[tid].count += 1;
        if (s === 'negative') themeBucketMap[tid].negative_count += 1;
        if (s === 'positive') themeBucketMap[tid].positive_count += 1;
        if (v.is_safety) themeBucketMap[tid].is_safety = true;
      } else {
        var labels = v.themes || v.labels || [];
        if (Array.isArray(labels)) {
          for (var j = 0; j < labels.length; j++) {
            var t = labels[j];
            var name = typeof t === 'string' ? t : t.theme_name_cn || t.theme_name || t.theme_id;
            if (name) themeMap[name] = (themeMap[name] || 0) + 1;
          }
        }
      }
      if (typeof v.rating === 'number' && !isNaN(v.rating) && v.rating > 0) {
        ratingSum += v.rating;
        ratedCount += 1;
      } else {
        unratedCount += 1;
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
    var allThemeBuckets = Object.keys(themeBucketMap)
      .map(function (k) {
        return themeBucketMap[k];
      })
      .sort(function (a, b) {
        if (a.is_safety && !b.is_safety) return -1;
        if (!a.is_safety && b.is_safety) return 1;
        return b.count - a.count;
      });
    var topThemeBuckets = allThemeBuckets.slice(0, 10);
    var otherBuckets = allThemeBuckets.slice(10);
    var otherVoices = 0;
    for (var oi = 0; oi < otherBuckets.length; oi++) otherVoices += otherBuckets[oi].count;
    var sourceDist = Object.keys(domainMap)
      .map(function (k) {
        return { domain: k, label_cn: DOMAIN_LABEL_MAP[k] || k, count: domainMap[k] };
      })
      .sort(function (a, b) {
        return b.count - a.count;
      });
    var countryDist = Object.keys(countryMap)
      .map(function (k) {
        return { country_code: k, count: countryMap[k] };
      })
      .sort(function (a, b) {
        return b.count - a.count;
      });
    return {
      total_matched: total,
      p0_count: p0Count,
      rated_count: ratedCount,
      unrated_count: unratedCount,
      avg_rating: ratedCount ? Math.round((ratingSum / ratedCount) * 100) / 100 : null,
      sentiment_counts: sent,
      theme_distribution: topThemeBuckets,
      theme_other_count: otherBuckets.length,
      theme_other_voices: otherVoices,
      source_counts: domainMap,
      country_counts: countryMap,
      source_distribution: sourceDist,
      country_distribution: countryDist,
      by_domain: toList(domainMap, 'domain'),
      by_country: toList(countryMap, 'country_code'),
      top_themes: toList(themeMap, 'theme_name_cn').slice(0, 8),
    };
  }

  function filterVoicesList(voices, body) {
    var kw = String(body.keyword || '').trim().toLowerCase();
    var question = String(body.question || '').trim().toLowerCase();
    var pid = body.product_id ? String(body.product_id).trim() : '';
    var scope = String(body.product_scope || 'all').toLowerCase();
    var sent = body.sentiment && body.sentiment !== 'ALL' ? String(body.sentiment).toLowerCase() : '';
    var dom = body.source_domain && body.source_domain !== 'ALL' ? String(body.source_domain).toLowerCase() : '';
    var lang = body.source_lang && body.source_lang !== 'ALL' ? String(body.source_lang).toLowerCase() : '';
    var ctry = body.country && body.country !== 'ALL' ? String(body.country).toUpperCase() : '';
    var rawRating = body.rating !== undefined && body.rating !== null ? String(body.rating).trim().toLowerCase() : '';
    var isUnrated = rawRating === 'unrated';
    var ratingNum = !isUnrated && rawRating && rawRating !== 'all' ? Number(rawRating) : 0;
    if (isNaN(ratingNum)) ratingNum = 0;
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
    var matchTerm = kw || (question && question.length <= 16 && !/本品|全部|原话|差评|好评|对比|最近|竞品|无星|工单|按当前|按筛选/.test(question) ? question : '');

    return voices.filter(function (v) {
      if (!includeVine && v.is_vine) return false;
      var isOwn = v.is_own === true || String(v.product_id || '').indexOf('prod_own') === 0;
      if (pid) {
        if (String(v.product_id || '') !== pid) return false;
      } else {
        if (scope === 'own' && !isOwn) return false;
        if ((scope === 'competitors' || scope === 'competitor') && isOwn) return false;
      }
      if (cutoffIso) {
        var od = String(v.occurred_at || '').slice(0, 10);
        if (od && od < cutoffIso) return false;
      }
      if (sent && String(v.sentiment || '').toLowerCase() !== sent) return false;
      if (dom) {
        var vd = String(v.source_domain || v.domain || '').toLowerCase();
        var isPriv = vd === 'ticket' || vd === 'service_ticket' || vd === 'return' || vd === 'zendesk' || vd === 'email' || vd === 'amazon_message' || vd === 'buyer_message' || vd === 'seller_feedback' || vd === 'fulfillment';
        if ((dom === 'public' || dom === 'review') && isPriv) return false;
        if (dom === 'review' && vd !== 'review') return false;
        if ((dom === 'private' || dom === 'private_all') && !isPriv) return false;
        if (dom !== 'public' && dom !== 'private' && dom !== 'private_all' && dom !== 'review' && vd !== dom) return false;
      }
      if (lang && String(v.source_lang || v.lang || '').toLowerCase() !== lang) return false;
      if (ctry && String(v.country_code || v.site || '').toUpperCase() !== ctry) return false;
      if (isUnrated) {
        if (v.rating !== null && v.rating !== undefined && v.rating !== '' && Number(v.rating) > 0) return false;
      } else if (ratingNum > 0) {
        if (v.rating === null || v.rating === undefined || Math.round(Number(v.rating)) !== ratingNum) return false;
      }
      if (themeId) {
        if (String(v.theme_id || '') !== themeId) {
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
      }
      if (matchTerm) {
        var hay = [
          v.content_redacted,
          v.translated_zh,
          v.translated_text_zh,
          v.text_zh,
          v.excerpt_zh,
          v.text,
          v.raw_text,
          v.title,
          v.theme_name,
          v.theme_name_cn,
          v.neutral_theme_name,
        ]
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
      return Promise.all([loadOverview(win), loadMeta()]).then(function (pair) {
        var ov = pair[0];
        var core = pair[1];
        var acts = getOrInitActions(core);
        var ensureOv = ov ? Promise.resolve(ov) : loadOverview('');
        return ensureOv.then(function (data) {
          var merged = applyActionsOverlayToOverview(data, acts);
          if (!fCountry && !fDomain) return jsonRes(merged);
          return loadVoices().then(function (voices) {
            var matched = filterVoicesList(voices, {
              product_scope: 'own',
              country: fCountry,
              source_domain: fDomain,
              window_days: win,
              include_vine: fVine,
            });
            if (matched.length === 0) {
              var emptyOv = JSON.parse(JSON.stringify(merged || {}));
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
            return jsonRes(merged);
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
        var actsData = getOrInitActions(core);
        var aid = qs.get('action_id');
        if (aid && Array.isArray(actsData.actions)) {
          var filteredActs = actsData.actions.filter(function (a) {
            return a.action_id === aid;
          });
          return jsonRes({
            total_actions: actsData.actions.length,
            relapsed_count: actsData.relapsed_count || 0,
            actions: filteredActs,
            attribution: actsData.attribution,
            selected_action_attribution:
              (filteredActs[0] && filteredActs[0].action_attribution) ||
              actsData.selected_action_attribution ||
              null,
          });
        }
        return jsonRes(actsData);
      }

      if (p === '/api/v1/workbench/actions/handoff' && method === 'POST') {
        var hbody = parseBody(init);
        var actsState = getOrInitActions(core);
        return loadOverview('').then(function (ov) {
          var nowMs = Date.now();
          var nowIso = new Date(nowMs).toISOString();
          var newId = 'act_preview_' + nowMs;
          var productId = hbody.product_id || 'prod_own_bs03';
          var themeId = hbody.theme_id || null;
          var itemType = hbody.item_type || 'improve';
          var severity = hbody.severity || 'P1';

          var findings = (ov && Array.isArray(ov.findings) ? ov.findings : []);
          var matchedFinding = null;
          for (var fi = 0; fi < findings.length; fi++) {
            var cand = findings[fi];
            var candIsOpp = cand.layer === 'opportunity';
            var reqIsOpp = itemType === 'action';
            if (cand.product_id === productId && cand.theme_id === themeId && candIsOpp === reqIsOpp) {
              matchedFinding = cand;
              break;
            }
          }
          if (!matchedFinding && themeId) {
            for (var fi2 = 0; fi2 < findings.length; fi2++) {
              if (findings[fi2].theme_id === themeId) {
                matchedFinding = findings[fi2];
                break;
              }
            }
          }

          var baseRate =
            matchedFinding && matchedFinding.own_public_rate_pct !== null && matchedFinding.own_public_rate_pct !== undefined
              ? Number(matchedFinding.own_public_rate_pct)
              : matchedFinding && matchedFinding.rate_pct !== null && matchedFinding.rate_pct !== undefined
                ? Number(matchedFinding.rate_pct)
                : 2.4;
          var baseSamples =
            matchedFinding && matchedFinding.own_public_denominator
              ? Number(matchedFinding.own_public_denominator)
              : matchedFinding && matchedFinding.denominator
                ? Number(matchedFinding.denominator)
                : 858;
          var baseNumerator =
            matchedFinding && matchedFinding.own_public_numerator !== undefined
              ? Number(matchedFinding.own_public_numerator)
              : matchedFinding && matchedFinding.numerator !== undefined
                ? Number(matchedFinding.numerator)
                : 0;
          var productTitle =
            (matchedFinding && matchedFinding.product_title) || 'BS03 主力款';
          var themeName =
            (matchedFinding && matchedFinding.theme_name) || hbody.title || '专项改良议题';

          var expertName = String(hbody.expert_name || hbody.expert_role || '质守').trim();
          var userCauseNote = String(hbody.confirmed_cause_note || hbody.note || '').trim();
          var combinedNote = '[指定专家] ' + expertName + (userCauseNote ? '\n' + userCauseNote : '');

          var tplAttr =
            (core && core.actions && core.actions.selected_action_attribution) ||
            (actsState.actions[0] && actsState.actions[0].action_attribution) ||
            null;

          var rawQuotes = (matchedFinding && Array.isArray(matchedFinding.quotes) ? matchedFinding.quotes : []);
          var selectedIds = Array.isArray(hbody.selected_quote_ids) ? hbody.selected_quote_ids : [];
          var beforeQuotes = [];
          if (selectedIds.length > 0 && rawQuotes.length > 0) {
            for (var qi = 0; qi < rawQuotes.length; qi++) {
              if (selectedIds.indexOf(rawQuotes[qi].voice_id) !== -1) {
                beforeQuotes.push(rawQuotes[qi]);
              }
            }
          }
          if (beforeQuotes.length === 0) {
            beforeQuotes = rawQuotes.slice(0, 4);
          }
          if (beforeQuotes.length === 0 && tplAttr && Array.isArray(tplAttr.before_quotes)) {
            beforeQuotes = tplAttr.before_quotes.slice(0, 3);
          }

          var synthSeries = [];
          if (matchedFinding && Array.isArray(matchedFinding.weekly_trend) && matchedFinding.weekly_trend.length > 0) {
            var compMed =
              matchedFinding.competitor_median_rate_pct !== null && matchedFinding.competitor_median_rate_pct !== undefined
                ? Number(matchedFinding.competitor_median_rate_pct)
                : 1.0;
            var recentPts = matchedFinding.weekly_trend.slice(-7);
            for (var wi = 0; wi < recentPts.length; wi++) {
              var wp = recentPts[wi];
              synthSeries.push({
                label: wp.label,
                treatment: wp.rate_pct !== undefined ? Number(wp.rate_pct) : 0,
                control: compMed,
                own_samples: wp.denominator || 24,
                control_samples: 16,
                control_small_sample: true,
                control_pooled: true,
                isIntervention: false,
              });
            }
          } else if (tplAttr && Array.isArray(tplAttr.series)) {
            synthSeries = JSON.parse(JSON.stringify(tplAttr.series));
          }

          var snapshot = {
            snapshot_id: 'snap_preview_' + nowMs,
            action_id: newId,
            product_id: productId,
            theme_id: themeId,
            baseline_rate_pct: baseRate,
            baseline_avg_rating: 4.21,
            baseline_samples: baseSamples,
            baseline_public_rate_pct: baseRate,
            baseline_public_numerator: baseNumerator,
            baseline_public_samples: baseSamples,
            quote_ids: selectedIds,
            confirmed_cause_note: combinedNote,
          };

          var actionAttr = {
            action_id: newId,
            product_id: productId,
            product_title: productTitle,
            theme_id: themeId,
            theme_name: themeName,
            scope_label: productTitle + ' · ' + themeName,
            metric_label: '「' + themeName + '」公开评论提及率',
            has_live_series: synthSeries.length > 0,
            has_intervention: false,
            before_rate_pct: baseRate,
            after_rate_pct: null,
            own_delta_pp: null,
            control_delta_pp: null,
            net_delta_pp: null,
            before_samples: baseSamples,
            after_samples: 0,
            before_quotes: beforeQuotes,
            after_quotes: [],
            baseline_snapshot: snapshot,
            private_channel_summary:
              (tplAttr && tplAttr.private_channel_summary) ||
              (actsState.attribution && actsState.attribution.private_channel_summary) ||
              null,
            series: synthSeries,
          };

          var item = {
            action_id: newId,
            product_id: productId,
            product_title: productTitle,
            theme_id: themeId,
            theme_name: themeName,
            app_task_id: 'app_tsk_preview_' + nowMs,
            title: hbody.title || productTitle + '：' + themeName,
            severity: severity,
            item_type: itemType,
            status: 'pending_handoff',
            status_cn: '待专家接单',
            retest_schedule_cn: '+7 / +21 / +30 天',
            sla_due_at: new Date(nowMs + 7200000).toISOString(),
            launched_at: null,
            created_at: nowIso,
            is_relapsed: 0,
            baseline_snapshot: snapshot,
            action_attribution: actionAttr,
          };

          if (!Array.isArray(actsState.actions)) actsState.actions = [];
          actsState.actions.unshift(item);
          actsState.total_actions = actsState.actions.length;
          actsState.selected_action_attribution = actionAttr;
          saveLocalActions();

          return jsonRes({
            ok: true,
            action_id: newId,
            app_task_id: item.app_task_id,
            status: 'pending_handoff',
            status_cn: '待专家接单',
            sla_due_at: item.sla_due_at,
            baseline_snapshot: snapshot,
            action: item,
          });
        });
      }

      var actSub = p.match(/^\/api\/v1\/workbench\/actions\/([^/]+)\/(note|status|retest)$/);
      if (actSub && method === 'POST') {
        var targetActId = decodeURIComponent(actSub[1]);
        var subOp = actSub[2];
        var mbody = parseBody(init);
        var curActs = getOrInitActions(core);
        var foundAct = null;
        if (Array.isArray(curActs.actions)) {
          for (var ai = 0; ai < curActs.actions.length; ai++) {
            if (curActs.actions[ai] && curActs.actions[ai].action_id === targetActId) {
              foundAct = curActs.actions[ai];
              break;
            }
          }
        }
        if (!foundAct) {
          return jsonRes({ ok: false, error: 'not_found', message: '未找到对应交接单。' }, 404);
        }

        if (subOp === 'status') {
          var nextAppStatus = String(mbody.app_status || '').trim();
          if (nextAppStatus === 'in_progress') {
            foundAct.status = 'app_in_progress';
            foundAct.status_cn = '方案核对中';
          } else if (nextAppStatus === 'launched') {
            foundAct.status = 'launched_waiting';
            foundAct.status_cn = '已落地 · 21天追踪中';
            foundAct.launched_at = mbody.launched_at || new Date().toISOString();
            if (foundAct.action_attribution) {
              foundAct.action_attribution.has_intervention = true;
            }
          }
          saveLocalActions();
          return jsonRes({
            ok: true,
            action_id: targetActId,
            status: foundAct.status,
            status_cn: foundAct.status_cn,
            launched_at: foundAct.launched_at || null,
          });
        }

        if (subOp === 'retest') {
          foundAct.status = 'improved';
          foundAct.status_cn = '口碑已改善';
          foundAct.is_relapsed = 0;
          var prevRate =
            foundAct.action_attribution && foundAct.action_attribution.before_rate_pct !== null && foundAct.action_attribution.before_rate_pct !== undefined
              ? Number(foundAct.action_attribution.before_rate_pct)
              : foundAct.baseline_snapshot && foundAct.baseline_snapshot.baseline_rate_pct !== null && foundAct.baseline_snapshot.baseline_rate_pct !== undefined
                ? Number(foundAct.baseline_snapshot.baseline_rate_pct)
                : typeof mbody.baseline_rate === 'number'
                  ? Math.round(mbody.baseline_rate * 1000) / 10
                  : 5.0;
          var afterRate =
            typeof mbody.current_rate === 'number'
              ? Math.round(mbody.current_rate * 1000) / 10
              : Math.max(0, Math.round(prevRate * 0.4 * 10) / 10);
          var ownDelta = Math.round((afterRate - prevRate) * 10) / 10;
          var ctrlDelta = 0.2;
          var netDelta = Math.round((ownDelta - ctrlDelta) * 10) / 10;
          if (!foundAct.action_attribution) {
            foundAct.action_attribution = {
              action_id: targetActId,
              product_id: foundAct.product_id || 'prod_own_bs03',
              product_title: foundAct.product_title || 'BS03 主力款',
              theme_id: foundAct.theme_id || null,
              theme_name: foundAct.theme_name || foundAct.title,
              scope_label: foundAct.title,
              metric_label: '公开评论提及率',
              has_live_series: false,
              has_intervention: true,
              before_rate_pct: prevRate,
              after_rate_pct: afterRate,
              own_delta_pp: ownDelta,
              control_delta_pp: ctrlDelta,
              net_delta_pp: netDelta,
              before_samples: (foundAct.baseline_snapshot && foundAct.baseline_snapshot.baseline_samples) || 858,
              after_samples: 42,
              before_quotes: [],
              after_quotes: [],
              series: [],
            };
          } else {
            foundAct.action_attribution.has_intervention = true;
            foundAct.action_attribution.after_rate_pct = afterRate;
            foundAct.action_attribution.after_samples = Math.max(24, Number(foundAct.action_attribution.after_samples || 42));
            foundAct.action_attribution.own_delta_pp = ownDelta;
            foundAct.action_attribution.control_delta_pp = ctrlDelta;
            foundAct.action_attribution.net_delta_pp = netDelta;
          }
          if (curActs.selected_action_attribution && curActs.selected_action_attribution.action_id === targetActId) {
            curActs.selected_action_attribution = foundAct.action_attribution;
          }
          saveLocalActions();
          return jsonRes({
            ok: true,
            action_id: targetActId,
            status: 'improved',
            status_cn: '口碑已改善',
            is_relapsed: false,
          });
        }

        if (subOp === 'note') {
          var noteText = String(mbody.note || '').trim();
          if (!noteText) {
            return jsonRes({ ok: false, updated: false, message: '补充说明不能为空。' }, 400);
          }
          var stamped = '[' + formatShortStamp(new Date()) + '] ' + noteText;
          if (!foundAct.baseline_snapshot) {
            foundAct.baseline_snapshot = {
              snapshot_id: 'snap_preview_' + Date.now(),
              action_id: targetActId,
              product_id: foundAct.product_id || 'prod_own_bs03',
              theme_id: foundAct.theme_id || null,
              baseline_rate_pct: null,
              baseline_avg_rating: null,
              baseline_samples: 0,
              confirmed_cause_note: stamped,
            };
          } else {
            var existingNote = String(foundAct.baseline_snapshot.confirmed_cause_note || '').trim();
            foundAct.baseline_snapshot.confirmed_cause_note = existingNote
              ? existingNote + '\n' + stamped
              : stamped;
          }
          if (foundAct.action_attribution && foundAct.action_attribution.baseline_snapshot) {
            foundAct.action_attribution.baseline_snapshot.confirmed_cause_note =
              foundAct.baseline_snapshot.confirmed_cause_note;
          }
          saveLocalActions();
          return jsonRes({
            ok: true,
            updated: true,
            action_id: targetActId,
            confirmed_cause_note: foundAct.baseline_snapshot.confirmed_cause_note,
          });
        }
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
          (!qbody.source_lang || qbody.source_lang === 'ALL') &&
          (!qbody.country || qbody.country === 'ALL') &&
          (!qbody.rating || qbody.rating === 'ALL') &&
          !qbody.product_id &&
          !qbody.window_days &&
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
        if (
          noFilters &&
          (qtxt === '异味' || qbody.keyword === '异味') &&
          (!qbody.sentiment || qbody.sentiment === 'ALL') &&
          core.query_odor
        ) {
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
