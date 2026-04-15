
    (function () {
      const svgNs = 'http://www.w3.org/2000/svg';
      const svgRoot = document.documentElement;
      const viewBox = svgRoot && svgRoot.viewBox ? svgRoot.viewBox.baseVal : null;
      const baseCanvasWidth = Number(viewBox ? viewBox.width : 1920) || 1920;
      const baseCanvasHeight = Number(viewBox ? viewBox.height : 1080) || 1080;
      const baseCanvasAspect = baseCanvasWidth / baseCanvasHeight;
      const zones = Array.from(document.querySelectorAll('.district-zone'));
      const toggles = Array.from(document.querySelectorAll('.legend-toggle'));
      const districtChartSlots = Array.from(document.querySelectorAll('.district-chart-slot'));
      const pageBackground = document.getElementById('page-background');
      const leftPanel = document.getElementById('left-panel');
      const mapStage = document.getElementById('map-stage');
      const activeDistrictOutline = document.getElementById('active-district-outline');
      const districtFilterLabel = document.getElementById('district-filter-label');
      const districtFilterHint = document.getElementById('district-filter-hint');
      const categoryGroup = document.getElementById('filter-category-group');
      const statusGroup = document.getElementById('filter-status-group');
      const leftPanelSurface = document.getElementById('left-panel-surface');
      const sectionCategory = document.getElementById('section-category');
      const sectionCategoryHeader = document.getElementById('section-category-header');
      const sectionCategoryHeaderBg = document.getElementById('section-category-header-bg');
      const sectionCategorySummary = document.getElementById('section-category-summary');
      const sectionCategoryChevron = document.getElementById('section-category-chevron');
      const sectionCategoryBody = document.getElementById('section-category-body');
      const sectionStatus = document.getElementById('section-status');
      const sectionStatusHeader = document.getElementById('section-status-header');
      const sectionStatusHeaderBg = document.getElementById('section-status-header-bg');
      const sectionStatusSummary = document.getElementById('section-status-summary');
      const sectionStatusChevron = document.getElementById('section-status-chevron');
      const sectionStatusBody = document.getElementById('section-status-body');
      const sectionDistrict = document.getElementById('section-district');
      const sectionDistrictHeader = document.getElementById('section-district-header');
      const sectionDistrictHeaderBg = document.getElementById('section-district-header-bg');
      const sectionDistrictSummary = document.getElementById('section-district-summary');
      const sectionDistrictChevron = document.getElementById('section-district-chevron');
      const sectionDistrictBody = document.getElementById('section-district-body');
      const sectionCards = document.getElementById('section-cards');
      const cardsViewportBg = document.getElementById('cards-viewport-bg');
      const cardsViewportClipRect = document.getElementById('cards-viewport-clip-rect');
      const cardsScrollViewport = document.getElementById('cards-scroll-viewport');
      const cardsContainer = document.getElementById('cards-container');
      const cardsScrollbar = document.getElementById('cards-scrollbar');
      const cardsScrollTrack = document.getElementById('cards-scroll-track');
      const cardsScrollThumb = document.getElementById('cards-scroll-thumb');
      const cardsCounter = document.getElementById('cards-counter');
      const modalGroup = document.getElementById('object-modal');
      const modalBackdrop = document.getElementById('object-modal-backdrop');
      const modalWindow = document.getElementById('object-modal-window');
      const modalSurface = document.getElementById('object-modal-surface');
      const modalContent = document.getElementById('object-modal-content');
      const modalClose = document.getElementById('object-modal-close');
      const modalCloseBg = document.getElementById('object-modal-close-bg');
      const modalCloseIcon = document.getElementById('object-modal-close-icon');
      const cookieBanner = document.getElementById('cookie-banner');
      const cookieBannerWindow = document.getElementById('cookie-banner-window');
      const cookieBannerSurface = document.getElementById('cookie-banner-surface');
      const cookieBannerTitle = document.getElementById('cookie-banner-title');
      const cookieBannerCopy = document.getElementById('cookie-banner-copy');
      const cookieBannerNote = document.getElementById('cookie-banner-note');
      const cookieAcceptButton = document.getElementById('cookie-accept');
      const cookieEssentialButton = document.getElementById('cookie-essential');
      const cookieAcceptBg = document.getElementById('cookie-accept-bg');
      const cookieEssentialBg = document.getElementById('cookie-essential-bg');
      const cookieAcceptText = document.getElementById('cookie-accept-text');
      const cookieEssentialText = document.getElementById('cookie-essential-text');
      const legendPanel = document.getElementById('legend-panel');
      const legendSurface = document.getElementById('legend-surface');
      const legendTitle = document.getElementById('legend-title');
      const legendNote = document.getElementById('legend-note');
      const legendPresetsTitle = document.getElementById('legend-presets-title');
      const legendPresets = document.getElementById('legend-presets');
      const legendChartKey = document.getElementById('legend-chart-key');
      const presetButtons = Array.from(document.querySelectorAll('.legend-preset'));
      const legendCategoryChips = Array.from(document.querySelectorAll('.legend-category-chip'));
      const chartsLegendToggle = toggles.find((toggle) => (toggle.getAttribute('data-targets') || '').includes('legend-chart-key')) || null;
      const registryNode = document.getElementById('repair-registry-data');
      const repairObjects = JSON.parse((registryNode ? registryNode.textContent : '[]') || '[]');
      const basePanelHeight = Number(leftPanelSurface ? leftPanelSurface.getAttribute('height') : '1080') || 1080;
      const basePanelWidth = Number(leftPanelSurface ? leftPanelSurface.getAttribute('width') : '396') || 396;
      const districtFilterBg = sectionDistrict ? sectionDistrict.querySelector('.filter-info-bg') : null;
      const statusColors = {
        'В работе': '#d97706',
        'План': '#2563eb',
        'Завершен': '#15803d',
        'Пауза': '#b42318'
      };
      const chartCategoryOrder = ['Образование', 'Здравоохранение', 'ЖКХ', 'Культура'];
      const chartCategoryColors = {
        'Образование': '#3478f6',
        'Здравоохранение': '#0f9f6e',
        'ЖКХ': '#e38b1f',
        'Культура': '#a855f7'
      };
      const presetDefinitions = {
        full: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
        analytics: [0, 2, 3, 4, 5, 7, 9],
        districts: [0, 2, 3, 4],
        transport: [0, 2, 5, 6, 11],
        terrain: [0, 1, 2, 5, 7, 9],
        hydro: [0, 1, 7, 8, 9, 10],
        settlements: [0, 2, 5, 11, 12],
        labels: [0, 3, 8, 10, 12],
        minimal: [0, 2, 4, 5]
      };
      const consentCookieName = 'eaomap_cookie_consent';
      const prefsCookieName = 'eaomap_interface_prefs';
      const storagePrefix = 'eaomap::';
      let activeCategory = 'Все';
      let activeStatus = 'Все';
      let activeDistrict = null;
      let activeLegendPreset = 'full';
      let activeModalObject = null;
      let activeModalPhotoIndex = 0;
      let currentCategoryOptionsCount = 0;
      let currentStatusOptionsCount = 0;
      let modalWidth = 820;
      let modalHeight = 620;
      let visibleCardLimit = 3;
      let cardsPanelHeight = 420;
      let activeCanvasWidth = baseCanvasWidth;
      let activeCanvasHeight = baseCanvasHeight;
      let activePanelHeight = basePanelHeight;
      let activePanelWidth = basePanelWidth;
      let activePanelInnerWidth = basePanelWidth - 44;
      let activeLegendWidth = Number(legendSurface ? legendSurface.getAttribute('width') : '404') || 404;
      let activeLegendHeight = Number(legendSurface ? legendSurface.getAttribute('height') : '720') || 720;
      let activeCardsViewportWidth = Math.max(180, activePanelInnerWidth - 28);
      let cardsViewportHeight = Math.max(120, cardsPanelHeight - 24);
      let cardsScrollTop = 0;
      let cardsScrollMax = 0;
      let cardsContentHeight = 0;
      let isDraggingCardsScroll = false;
      let cardsDragOffset = 0;
      let cookieConsentMode = null;
      let restoredToggleStates = null;
      let sectionExpandedState = {
        category: false,
        status: false,
        district: true
      };

      function syncActiveDistrictOutline() {
        if (!activeDistrictOutline) {
          return;
        }
        if (!activeDistrict) {
          activeDistrictOutline.setAttribute('d', '');
          return;
        }
        const zone = zones.find(function (entry) {
          return (entry.getAttribute('data-name') || '') === activeDistrict;
        });
        activeDistrictOutline.setAttribute('d', zone ? (zone.getAttribute('d') || '') : '');
      }

      function activate(zone) {
        activeDistrict = zone ? zone.getAttribute('data-name') : null;
        syncActiveDistrictOutline();
        cardsScrollTop = 0;
        updateDistrictFilter();
        renderCards();
        persistInterfacePrefs();
      }

      function clearActiveZone() {
        activate(null);
      }

      function setToggleState(toggle, isVisible) {
        const targets = (toggle.getAttribute('data-targets') || '')
          .split(',')
          .map((value) => value.trim())
          .filter(Boolean);

        targets.forEach((targetId) => {
          const layer = document.getElementById(targetId);
          if (layer) {
            layer.classList.toggle('is-hidden', !isVisible);
          }
        });

        toggle.classList.toggle('is-off', !isVisible);
        toggle.setAttribute('aria-checked', isVisible ? 'true' : 'false');
      }

      function syncPresetButtons() {
        presetButtons.forEach((button) => {
          const isActive = activeLegendPreset && button.getAttribute('data-preset') === activeLegendPreset;
          button.classList.toggle('is-active', Boolean(isActive));
          button.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        });
      }

      function applyLegendPreset(presetName) {
        const visibleIndexes = new Set(presetDefinitions[presetName] || []);
        toggles.forEach((toggle) => {
          const toggleIndex = Number(toggle.getAttribute('data-index') || '-1');
          setToggleState(toggle, visibleIndexes.has(toggleIndex));
        });
        activeLegendPreset = presetName;
        syncPresetButtons();
      }

      function createSvgElement(tagName, attrs) {
        const element = document.createElementNS(svgNs, tagName);
        Object.entries(attrs || {}).forEach(([key, value]) => {
          element.setAttribute(key, value);
        });
        return element;
      }

      function clearNode(node) {
        while (node.firstChild) {
          node.removeChild(node.firstChild);
        }
      }

      function getCookie(name) {
        const prefix = `${name}=`;
        const fromCookie = document.cookie
          .split(';')
          .map((part) => part.trim())
          .filter(Boolean)
          .reduce(function (found, part) {
            if (found !== null || !part.startsWith(prefix)) {
              return found;
            }
            try {
              return decodeURIComponent(part.slice(prefix.length));
            } catch (_error) {
              return part.slice(prefix.length);
            }
          }, null);
        if (fromCookie !== null) {
          return fromCookie;
        }
        try {
          return window.localStorage.getItem(`${storagePrefix}${name}`);
        } catch (_error) {
          return null;
        }
      }

      function setCookie(name, value, days) {
        const expires = new Date(Date.now() + (days * 24 * 60 * 60 * 1000)).toUTCString();
        document.cookie = `${name}=${encodeURIComponent(String(value))}; expires=${expires}; path=/; SameSite=Lax`;
        try {
          window.localStorage.setItem(`${storagePrefix}${name}`, String(value));
        } catch (_error) {
          // ignore storage failures
        }
      }

      function deleteCookie(name) {
        document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; SameSite=Lax`;
        try {
          window.localStorage.removeItem(`${storagePrefix}${name}`);
        } catch (_error) {
          // ignore storage failures
        }
      }

      function currentInterfacePrefs() {
        return {
          category: activeCategory,
          status: activeStatus,
          district: activeDistrict,
          legendPreset: activeLegendPreset,
          panelSections: sectionExpandedState,
          toggleStates: toggles.map(function (toggle) {
            return !toggle.classList.contains('is-off');
          })
        };
      }

      function persistInterfacePrefs() {
        if (cookieConsentMode !== 'accepted') {
          return;
        }
        setCookie(prefsCookieName, JSON.stringify(currentInterfacePrefs()), 180);
      }

      function restoreInterfacePrefs() {
        const consentValue = getCookie(consentCookieName);
        if (consentValue === 'accepted' || consentValue === 'essential') {
          cookieConsentMode = consentValue;
        }
        if (cookieConsentMode !== 'accepted') {
          restoredToggleStates = null;
          return;
        }

        const rawPrefs = getCookie(prefsCookieName);
        if (!rawPrefs) {
          return;
        }

        try {
          const parsed = JSON.parse(rawPrefs);
          const categories = new Set(['Все'].concat(Array.from(new Set(repairObjects.map(function (item) { return item.category; })))));
          const statuses = new Set(['Все'].concat(Array.from(new Set(repairObjects.map(function (item) { return item.status; })))));
          if (parsed && categories.has(parsed.category)) {
            activeCategory = parsed.category;
          }
          if (parsed && statuses.has(parsed.status)) {
            activeStatus = parsed.status;
          }
          if (parsed && typeof parsed.district === 'string' && parsed.district.length) {
            activeDistrict = parsed.district;
          } else if (parsed && parsed.district === null) {
            activeDistrict = null;
          }
          if (parsed && typeof parsed.legendPreset === 'string' && Object.prototype.hasOwnProperty.call(presetDefinitions, parsed.legendPreset)) {
            activeLegendPreset = parsed.legendPreset;
            restoredToggleStates = null;
          } else if (parsed && parsed.legendPreset === null && Array.isArray(parsed.toggleStates)) {
            activeLegendPreset = null;
            restoredToggleStates = parsed.toggleStates.map(Boolean);
          }
          if (parsed && parsed.panelSections && typeof parsed.panelSections === 'object') {
            sectionExpandedState = {
              category: parsed.panelSections.category === true,
              status: parsed.panelSections.status === true,
              district: parsed.panelSections.district !== false
            };
          }
        } catch (_error) {
          deleteCookie(prefsCookieName);
        }
      }

      function applyInitialLegendState() {
        if (activeLegendPreset && Object.prototype.hasOwnProperty.call(presetDefinitions, activeLegendPreset)) {
          applyLegendPreset(activeLegendPreset);
          return;
        }
        if (Array.isArray(restoredToggleStates) && restoredToggleStates.length) {
          toggles.forEach(function (toggle, index) {
            setToggleState(toggle, restoredToggleStates[index] !== false);
          });
          syncPresetButtons();
          return;
        }
        applyLegendPreset('full');
      }

      function updateCookieBannerVisibility() {
        if (!cookieBanner) {
          return;
        }
        const hasDecision = cookieConsentMode === 'accepted' || cookieConsentMode === 'essential';
        cookieBanner.classList.toggle('is-hidden', hasDecision);
        cookieBanner.setAttribute('aria-hidden', hasDecision ? 'true' : 'false');
      }

      function getViewportRect() {
        const rect = svgRoot.getBoundingClientRect();
        return {
          width: rect.width || window.innerWidth || baseCanvasWidth,
          height: rect.height || window.innerHeight || baseCanvasHeight
        };
      }

      function getViewportWidth() {
        return getViewportRect().width;
      }

      function setTranslate(node, x, y) {
        if (node) {
          node.setAttribute('transform', `translate(${x} ${y})`);
        }
      }

      function measureGroupHeight(node) {
        if (!node || !node.childNodes.length) {
          return 0;
        }
        try {
          return Math.ceil(node.getBBox().height);
        } catch (_error) {
          return 0;
        }
      }

      function syncCanvas(viewport) {
        const safeHeight = Math.max(1, viewport.height || baseCanvasHeight);
        const viewportAspect = Math.max(0.6, (viewport.width || baseCanvasWidth) / safeHeight);

        if (viewportAspect >= baseCanvasAspect) {
          activeCanvasHeight = baseCanvasHeight;
          activeCanvasWidth = Math.max(baseCanvasWidth, Math.round(baseCanvasHeight * viewportAspect));
        } else {
          activeCanvasWidth = baseCanvasWidth;
          activeCanvasHeight = Math.max(baseCanvasHeight, Math.round(baseCanvasWidth / viewportAspect));
        }

        svgRoot.setAttribute('viewBox', `0 0 ${activeCanvasWidth} ${activeCanvasHeight}`);
        if (pageBackground) {
          pageBackground.setAttribute('width', String(activeCanvasWidth));
          pageBackground.setAttribute('height', String(activeCanvasHeight));
        }
        if (modalBackdrop) {
          modalBackdrop.setAttribute('width', String(activeCanvasWidth));
          modalBackdrop.setAttribute('height', String(activeCanvasHeight));
        }
        activePanelHeight = activeCanvasHeight;
        if (leftPanelSurface) {
          leftPanelSurface.setAttribute('height', String(activePanelHeight));
        }
      }

      function layoutLeftPanel(viewportWidth) {
        const compact = viewportWidth < 1520;
        const narrow = viewportWidth < 1220;
        const cardsInsetX = 8;
        const scrollbarWidth = 8;
        const scrollbarGap = 10;
        activePanelWidth = narrow ? 340 : compact ? 366 : basePanelWidth;
        activePanelInnerWidth = activePanelWidth - 44;
        activeCardsViewportWidth = Math.max(182, activePanelInnerWidth - (cardsInsetX * 2) - scrollbarWidth - scrollbarGap);

        if (leftPanelSurface) {
          leftPanelSurface.setAttribute('width', String(activePanelWidth));
          leftPanelSurface.setAttribute('height', String(activePanelHeight));
        }
        if (districtFilterBg) {
          districtFilterBg.setAttribute('width', String(activePanelInnerWidth));
        }
        if (districtFilterHint) {
          districtFilterHint.setAttribute('x', String(activePanelInnerWidth - 14));
        }
        [
          [sectionCategoryHeaderBg, sectionCategorySummary],
          [sectionStatusHeaderBg, sectionStatusSummary],
          [sectionDistrictHeaderBg, sectionDistrictSummary]
        ].forEach(function (entry) {
          const headerBg = entry[0];
          const summary = entry[1];
          if (headerBg) {
            headerBg.setAttribute('width', String(activePanelInnerWidth));
          }
          if (summary) {
            summary.setAttribute('x', String(activePanelInnerWidth - 36));
          }
        });
        if (cardsCounter) {
          cardsCounter.setAttribute('x', String(activePanelInnerWidth));
        }
        if (cardsViewportBg) {
          cardsViewportBg.setAttribute('width', String(activePanelInnerWidth));
        }
        if (cardsScrollViewport) {
          setTranslate(cardsScrollViewport, cardsInsetX, 42);
        }
        if (cardsScrollbar) {
          setTranslate(cardsScrollbar, activePanelInnerWidth - cardsInsetX - scrollbarWidth, 42);
        }
        if (leftPanel) {
          setTranslate(leftPanel, 0, 0);
        }
        updatePanelSectionSummaries();
      }

      function clampCardsScroll(nextValue) {
        return Math.max(0, Math.min(cardsScrollMax, nextValue));
      }

      function syncCardsScrollThumb() {
        if (!cardsScrollTrack || !cardsScrollThumb) {
          return;
        }

        const trackHeight = Math.max(0, cardsViewportHeight);
        cardsScrollTrack.setAttribute('height', String(trackHeight));

        if (cardsScrollMax <= 0 || cardsContentHeight <= cardsViewportHeight + 2) {
          cardsScrollThumb.classList.add('is-hidden');
          cardsScrollTrack.classList.add('is-hidden');
          return;
        }

        cardsScrollThumb.classList.remove('is-hidden');
        cardsScrollTrack.classList.remove('is-hidden');
        const thumbHeight = Math.max(46, Math.round((cardsViewportHeight / cardsContentHeight) * trackHeight));
        const thumbTravel = Math.max(0, trackHeight - thumbHeight);
        const thumbY = thumbTravel <= 0 ? 0 : Math.round((cardsScrollTop / cardsScrollMax) * thumbTravel);
        cardsScrollThumb.setAttribute('height', String(thumbHeight));
        cardsScrollThumb.setAttribute('y', String(thumbY));
      }

      function setCardsScroll(nextValue, shouldRender) {
        const clamped = clampCardsScroll(nextValue);
        if (clamped === cardsScrollTop) {
          syncCardsScrollThumb();
          return;
        }
        cardsScrollTop = clamped;
        if (shouldRender) {
          renderCards();
          return;
        }
        syncCardsScrollThumb();
      }

      function scrollCardsBy(delta) {
        if (cardsScrollMax <= 0) {
          return;
        }
        setCardsScroll(cardsScrollTop + delta, true);
      }

      function layoutMapStage(viewportWidth) {
        if (!mapStage) {
          return;
        }

        const horizontalGap = viewportWidth < 1280 ? 28 : 40;
        const verticalGap = viewportWidth < 1280 ? 26 : 14;
        const mapBox = mapStage.getBBox();
        const stageLeft = activePanelWidth + horizontalGap;
        const stageRight = activeCanvasWidth - activeLegendWidth - horizontalGap;
        const availableWidth = Math.max(280, stageRight - stageLeft);
        const targetX = stageLeft + Math.max(0, Math.round((availableWidth - mapBox.width) / 2));
        const targetY = Math.max(verticalGap, Math.round((activeCanvasHeight - mapBox.height) / 2));

        setTranslate(mapStage, targetX - mapBox.x, targetY - mapBox.y);
      }

      function splitText(value, limit, maxLines) {
        if (!value) {
          return [];
        }
        const words = String(value).split(/\s+/).filter(Boolean);
        if (!words.length) {
          return [''];
        }

        const lines = [];
        let current = '';
        words.forEach((word) => {
          const candidate = current ? `${current} ${word}` : word;
          if (candidate.length <= limit || !current) {
            current = candidate;
            return;
          }
          lines.push(current);
          current = word;
        });
        if (current) {
          lines.push(current);
        }
        if (lines.length <= maxLines) {
          return lines;
        }

        const trimmed = lines.slice(0, maxLines);
        const lastIndex = trimmed.length - 1;
        trimmed[lastIndex] = truncateText(trimmed[lastIndex], Math.max(6, limit - 1));
        return trimmed;
      }

      function appendTextLines(parent, lines, x, y, className, lineHeight, extraAttrs) {
        lines.forEach((line, index) => {
          const textNode = createSvgElement('text', Object.assign({
            x: String(x),
            y: String(y + (index * lineHeight)),
            class: className
          }, extraAttrs || {}));
          textNode.textContent = line;
          parent.appendChild(textNode);
        });
      }

      function appendMiniIcon(parent, iconName, x, y, color, size) {
        const icon = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const unit = size / 12;

        if (iconName === 'cross') {
          icon.appendChild(createSvgElement('rect', {
            x: String(4.4 * unit),
            y: String(1.2 * unit),
            width: String(3.2 * unit),
            height: String(9.6 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(4.4 * unit),
            width: String(9.6 * unit),
            height: String(3.2 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
        } else if (iconName === 'book') {
          icon.appendChild(createSvgElement('rect', {
            x: String(1.3 * unit),
            y: String(2.1 * unit),
            width: String(4.2 * unit),
            height: String(7.1 * unit),
            rx: String(0.9 * unit),
            fill: color,
            'fill-opacity': '0.16',
            stroke: color,
            'stroke-width': String(1.05 * unit)
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(6.5 * unit),
            y: String(2.1 * unit),
            width: String(4.2 * unit),
            height: String(7.1 * unit),
            rx: String(0.9 * unit),
            fill: color,
            'fill-opacity': '0.16',
            stroke: color,
            'stroke-width': String(1.05 * unit)
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(6 * unit),
            y1: String(2.3 * unit),
            x2: String(6 * unit),
            y2: String(9.1 * unit),
            stroke: color,
            'stroke-width': String(0.9 * unit),
            'stroke-linecap': 'round'
          }));
        } else if (iconName === 'grid') {
          [[1.4, 1.8], [6.2, 1.8], [1.4, 6.6], [6.2, 6.6]].forEach((point) => {
            icon.appendChild(createSvgElement('rect', {
              x: String(point[0] * unit),
              y: String(point[1] * unit),
              width: String(3.4 * unit),
              height: String(3.4 * unit),
              rx: String(0.8 * unit),
              fill: color
            }));
          });
        } else if (iconName === 'star') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${6 * unit} ${0.8 * unit} L ${7.6 * unit} ${4.3 * unit} L ${11.4 * unit} ${4.8 * unit} L ${8.6 * unit} ${7.4 * unit} L ${9.4 * unit} ${11.1 * unit} L ${6 * unit} ${9.2 * unit} L ${2.6 * unit} ${11.1 * unit} L ${3.4 * unit} ${7.4 * unit} L ${0.6 * unit} ${4.8 * unit} L ${4.4 * unit} ${4.3 * unit} Z`,
            fill: color
          }));
        } else if (iconName === 'tool') {
          const toolGroup = createSvgElement('g', { transform: `rotate(-35 ${6 * unit} ${6 * unit})` });
          toolGroup.appendChild(createSvgElement('rect', {
            x: String(5 * unit),
            y: String(2 * unit),
            width: String(2 * unit),
            height: String(8 * unit),
            rx: String(0.8 * unit),
            fill: color
          }));
          toolGroup.appendChild(createSvgElement('rect', {
            x: String(2.2 * unit),
            y: String(1.2 * unit),
            width: String(7.2 * unit),
            height: String(2.2 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(toolGroup);
        } else if (iconName === 'check') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${2 * unit} ${6.4 * unit} L ${4.7 * unit} ${9 * unit} L ${10.2 * unit} ${2.8 * unit}`,
            fill: 'none',
            stroke: color,
            'stroke-width': String(1.9 * unit),
            'stroke-linecap': 'round',
            'stroke-linejoin': 'round'
          }));
        } else if (iconName === 'pause') {
          icon.appendChild(createSvgElement('rect', {
            x: String(2.6 * unit),
            y: String(2 * unit),
            width: String(2.4 * unit),
            height: String(8 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(7 * unit),
            y: String(2 * unit),
            width: String(2.4 * unit),
            height: String(8 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
        } else if (iconName === 'pin') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${6 * unit} ${11.2 * unit} C ${4.1 * unit} ${8.9 * unit}, ${2.8 * unit} ${7.4 * unit}, ${2.8 * unit} ${5.5 * unit} A ${3.2 * unit} ${3.2 * unit} 0 1 1 ${9.2 * unit} ${5.5 * unit} C ${9.2 * unit} ${7.4 * unit}, ${7.9 * unit} ${8.9 * unit}, ${6 * unit} ${11.2 * unit} Z`,
            fill: color
          }));
          icon.appendChild(createSvgElement('circle', {
            cx: String(6 * unit),
            cy: String(5.2 * unit),
            r: String(1.3 * unit),
            fill: '#ffffff',
            'fill-opacity': '0.92'
          }));
        } else if (iconName === 'calendar') {
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(2.2 * unit),
            width: String(9.6 * unit),
            height: String(8.3 * unit),
            rx: String(1.4 * unit),
            fill: color,
            'fill-opacity': '0.15',
            stroke: color,
            'stroke-width': String(1 * unit)
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(3.2 * unit),
            width: String(9.6 * unit),
            height: String(2.2 * unit),
            rx: String(1 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(3.5 * unit),
            y1: String(1.3 * unit),
            x2: String(3.5 * unit),
            y2: String(3.3 * unit),
            stroke: color,
            'stroke-width': String(1.2 * unit),
            'stroke-linecap': 'round'
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(8.5 * unit),
            y1: String(1.3 * unit),
            x2: String(8.5 * unit),
            y2: String(3.3 * unit),
            stroke: color,
            'stroke-width': String(1.2 * unit),
            'stroke-linecap': 'round'
          }));
        } else {
          icon.appendChild(createSvgElement('circle', {
            cx: String(6 * unit),
            cy: String(6 * unit),
            r: String(3.4 * unit),
            fill: color
          }));
        }

        parent.appendChild(icon);
        return icon;
      }

      function appendPreviewArtwork(parent, item, x, y, size, compact) {
        const palette = cardPalette(item.category);
        const preview = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const radius = compact ? 22 : 24;
        const inset = compact ? 7 : 9;
        const innerSize = size - (inset * 2);
        preview.appendChild(createSvgElement('rect', {
          x: '0',
          y: '0',
          width: String(size),
          height: String(size),
          rx: String(radius),
          fill: '#ffffff',
          stroke: palette.soft,
          'stroke-width': '1.2'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(inset),
          y: String(inset),
          width: String(innerSize),
          height: String(innerSize),
          rx: String(Math.max(14, radius - 6)),
          fill: palette.bg
        }));
        preview.appendChild(createSvgElement('circle', {
          cx: String(Math.round(inset + (innerSize * 0.2))),
          cy: String(Math.round(inset + (innerSize * 0.18))),
          r: String(Math.round(size * 0.12)),
          fill: palette.accent
        }));
        appendMiniIcon(
          preview,
          palette.icon,
          Math.round(inset + (innerSize * 0.14)),
          Math.round(inset + (innerSize * 0.12)),
          '#ffffff',
          Math.round(size * 0.12)
        );
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.42))),
          y: String(Math.round(inset + (innerSize * 0.1))),
          width: String(Math.round(innerSize * 0.42)),
          height: String(Math.round(size * 0.18)),
          rx: String(Math.round(size * 0.08)),
          fill: '#ffffff',
          'fill-opacity': '0.86'
        }));
        const shortLabel = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.63))),
          y: String(Math.round(inset + (innerSize * 0.225))),
          class: 'card-thumb-pill-text',
          fill: palette.accentDeep
        });
        shortLabel.textContent = palette.short;
        preview.appendChild(shortLabel);
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.12))),
          y: String(Math.round(inset + (innerSize * 0.42))),
          width: String(Math.round(innerSize * 0.76)),
          height: String(Math.round(size * 0.11)),
          rx: String(Math.round(size * 0.055)),
          fill: palette.soft,
          'fill-opacity': '0.88'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.12))),
          y: String(Math.round(inset + (innerSize * 0.68))),
          width: String(Math.round(innerSize * 0.76)),
          height: String(Math.round(size * 0.16)),
          rx: String(Math.round(size * 0.08)),
          fill: '#ffffff',
          'fill-opacity': '0.94'
        }));
        const locality = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.5))),
          y: String(Math.round(inset + (innerSize * 0.78))),
          class: 'card-thumb-locality-text'
        });
        locality.textContent = truncateText(item.locality, compact ? 12 : 18);
        locality.setAttribute('fill', '#243445');
        preview.appendChild(locality);
        const subtitle = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.5))),
          y: String(Math.round(inset + (innerSize * 0.91))),
          class: 'card-thumb-subtitle'
        });
        subtitle.textContent = truncateText(item.category, compact ? 13 : 16);
        preview.appendChild(subtitle);
        parent.appendChild(preview);
      }

      function appendObjectPreview(parent, item, x, y, size) {
        appendPreviewArtwork(parent, item, x, y, size, false);
      }

      function appendModalInfoCard(parent, label, value, x, y, width) {
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });
        group.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(width), height: '68', rx: '18', class: 'modal-info-card' }));
        const labelNode = createSvgElement('text', { x: '16', y: '20', class: 'modal-section-title' });
        labelNode.textContent = label;
        group.appendChild(labelNode);
        const valueLines = splitText(String(value || '—'), Math.max(18, Math.floor(width / 10)), 2);
        appendTextLines(group, valueLines, 16, 40, 'modal-value', 16);
        parent.appendChild(group);
      }

      function resolveTagStyle(tag, item) {
        const value = String(tag || '');
        const normalized = value.toLowerCase();
        const locality = String(item && item.locality ? item.locality : '').toLowerCase();
        const palette = cardPalette(item && item.category ? item.category : '');

        if (normalized.includes('капремонт')) {
          return { icon: 'tool', bg: '#fff3d4', stroke: '#f59e0b', text: '#8a4b00' };
        }
        if (normalized.includes('образ')) {
          return { icon: 'book', bg: '#e8f1ff', stroke: '#2563eb', text: '#1d4ed8' };
        }
        if (normalized.includes('медиц') || normalized.includes('здрав')) {
          return { icon: 'cross', bg: '#dcfce7', stroke: '#16a34a', text: '#166534' };
        }
        if (normalized.includes('жкх') || normalized.includes('инфраструкт')) {
          return { icon: 'grid', bg: '#fff1cf', stroke: '#d97706', text: '#92400e' };
        }
        if (normalized.includes('культур') || normalized.includes('простран')) {
          return { icon: 'star', bg: '#ffe4ef', stroke: '#db2777', text: '#9d174d' };
        }
        if (
          normalized === locality
          || normalized === 'еао'
          || normalized.includes('район')
          || normalized.includes('округ')
          || normalized.includes('область')
        ) {
          return { icon: 'pin', bg: '#e0f2fe', stroke: '#0284c7', text: '#0c4a6e' };
        }
        return { icon: palette.icon, bg: palette.bg, stroke: palette.accent, text: palette.text };
      }

      function measureTagChipLayout(tags, maxWidth, options) {
        const settings = options || {};
        const item = settings.item || {};
        const compact = Boolean(settings.compact);
        const wrap = settings.wrap !== false;
        const limit = Number(settings.limit || (compact ? 2 : 7));
        const maxRows = Number(settings.maxRows || 0);
        const chipHeight = compact ? 22 : 24;
        const gapX = compact ? 4 : 8;
        const gapY = compact ? 6 : 8;
        const charWidth = compact ? 5.0 : 6.2;
        const minWidth = compact ? 56 : 82;
        const iconOffset = compact ? 14 : 20;
        const baseTextLimit = compact ? 8 : 18;
        const safeWidth = Math.max(minWidth, Number(maxWidth || 0));
        let cursorX = 0;
        let cursorY = 0;
        let rowIndex = 0;
        let bottom = 0;
        const placements = [];

        for (const rawTag of (tags || []).filter(Boolean).slice(0, limit)) {
          let label = truncateText(String(rawTag), baseTextLimit);
          let chipWidth = Math.max(minWidth, Math.round((label.length * charWidth) + 28 + iconOffset));
          chipWidth = Math.min(chipWidth, safeWidth);

          if (wrap && cursorX + chipWidth > safeWidth && cursorX > 0) {
            if (maxRows && rowIndex + 1 >= maxRows) {
              break;
            }
            cursorX = 0;
            cursorY += chipHeight + gapY;
            rowIndex += 1;
          }

          if (!wrap && cursorX + chipWidth > safeWidth && cursorX > 0) {
            break;
          }

          const availableChars = Math.max(6, Math.floor((chipWidth - 32 - iconOffset) / charWidth));
          label = truncateText(String(rawTag), availableChars);

          placements.push({
            x: cursorX,
            y: cursorY,
            width: chipWidth,
            height: chipHeight,
            label,
            theme: resolveTagStyle(rawTag, item)
          });
          bottom = Math.max(bottom, cursorY + chipHeight);
          cursorX += chipWidth + gapX;
        }

        return {
          chipHeight,
          height: placements.length ? bottom : 0,
          placements,
          rows: placements.length ? rowIndex + 1 : 0
        };
      }

      function appendTagChips(parent, tags, x, y, maxWidth, options) {
        const settings = options || {};
        const compact = Boolean(settings.compact);
        const layout = settings.layout || measureTagChipLayout(tags, maxWidth, settings);
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });

        layout.placements.forEach((placement) => {
          const chip = createSvgElement('g', { transform: `translate(${placement.x} ${placement.y})` });
          chip.appendChild(createSvgElement('rect', {
            x: '0',
            y: '0',
            width: String(placement.width),
            height: String(placement.height),
            rx: String(Math.round(placement.height / 2)),
            fill: placement.theme.bg,
            stroke: placement.theme.stroke,
            'stroke-opacity': '0.20',
            'stroke-width': '1'
          }));
          chip.appendChild(createSvgElement('circle', {
            cx: compact ? '11' : '12',
            cy: compact ? '11' : '12',
            r: compact ? '7' : '7.5',
            fill: placement.theme.stroke,
            'fill-opacity': '0.18'
          }));
          appendMiniIcon(chip, placement.theme.icon, compact ? 5 : 6, compact ? 5 : 6, placement.theme.stroke, compact ? 12 : 12);
          const chipText = createSvgElement('text', {
            x: String(compact ? 22 : 24),
            y: String(Math.round(placement.height / 2) + 1),
            class: compact ? 'card-tag-text' : 'modal-chip-text',
            fill: placement.theme.text
          });
          chipText.textContent = placement.label;
          chip.appendChild(chipText);
          group.appendChild(chip);
        });

        parent.appendChild(group);
        return {
          group,
          height: layout.height,
          rendered: layout.placements.length,
          rows: layout.rows
        };
      }

      function appendModalTags(parent, tags, x, y, maxWidth, item) {
        appendTagChips(parent, tags, x, y, maxWidth, { item, limit: 7, compact: false, wrap: true });
      }

      function getModalPhotos(item) {
        const photos = Array.isArray(item && item.photos)
          ? item.photos.filter(function (photo) { return photo && (photo.src || photo.caption || photo.updated_at); })
          : [];
        if (photos.length) {
          return photos;
        }
        return [
          {
            src: '',
            alt: item && item.name ? item.name : 'Фото объекта',
            caption: item && item.locality ? `Объект в ${item.locality}` : 'Фото объекта',
            updated_at: item && item.updated_at ? item.updated_at : '—',
            stage: item && item.stage ? item.stage : ''
          }
        ];
      }

      function setModalPhotoIndex(nextIndex) {
        if (!activeModalObject) {
          return;
        }
        const photos = getModalPhotos(activeModalObject);
        if (!photos.length) {
          activeModalPhotoIndex = 0;
          return;
        }
        const photoCount = photos.length;
        activeModalPhotoIndex = ((nextIndex % photoCount) + photoCount) % photoCount;
        renderObjectModal(activeModalObject);
      }

      function appendSliderButton(parent, direction, x, y, label) {
        const button = createSvgElement('g', {
          transform: `translate(${x} ${y})`,
          class: 'modal-slider-button',
          tabindex: '0',
          role: 'button',
          'aria-label': label
        });
        button.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: '18', class: 'modal-slider-button-bg' }));
        const arrow = direction < 0
          ? 'M 5 -8 L -3 0 L 5 8'
          : 'M -5 -8 L 3 0 L -5 8';
        button.appendChild(createSvgElement('path', { d: arrow, class: 'modal-slider-button-icon' }));
        button.addEventListener('click', function () {
          setModalPhotoIndex(activeModalPhotoIndex + direction);
        });
        button.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setModalPhotoIndex(activeModalPhotoIndex + direction);
          }
        });
        parent.appendChild(button);
      }

      function appendModalPhotoSlider(parent, item, x, y, width, height) {
        const photos = getModalPhotos(item);
        activeModalPhotoIndex = Math.max(0, Math.min(activeModalPhotoIndex, photos.length - 1));
        const photo = photos[activeModalPhotoIndex];
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const shellHeight = Math.max(220, height);
        const footerReserve = photos.length > 1 ? 86 : 70;
        const frameMaxWidth = Math.max(220, width - 36);
        const frameMaxHeight = Math.max(160, shellHeight - footerReserve - 18);
        let frameWidth = frameMaxWidth;
        let frameHeight = Math.round((frameWidth * 9) / 16);
        if (frameHeight > frameMaxHeight) {
          frameHeight = frameMaxHeight;
          frameWidth = Math.round((frameHeight * 16) / 9);
        }
        frameWidth = Math.max(220, Math.min(frameWidth, frameMaxWidth));
        frameHeight = Math.max(124, Math.round((frameWidth * 9) / 16));
        const frameX = Math.round((width - frameWidth) / 2);
        const frameY = 18;
        group.appendChild(createSvgElement('rect', {
          x: '0',
          y: '0',
          width: String(width),
          height: String(shellHeight),
          rx: '24',
          class: 'modal-gallery-shell'
        }));
        group.appendChild(createSvgElement('rect', {
          x: String(frameX),
          y: String(frameY),
          width: String(frameWidth),
          height: String(frameHeight),
          rx: '20',
          class: 'modal-gallery-frame'
        }));

        if (photo && photo.src) {
          group.appendChild(createSvgElement('image', {
            href: String(photo.src),
            x: String(frameX),
            y: String(frameY),
            width: String(frameWidth),
            height: String(frameHeight),
            preserveAspectRatio: 'xMidYMid slice',
            clipPath: 'none',
            class: 'modal-gallery-image'
          }));
        } else {
          appendObjectPreview(
            group,
            item,
            Math.round(frameX + ((frameWidth - 188) / 2)),
            Math.round(frameY + ((frameHeight - 188) / 2)),
            188
          );
        }

        const overlayY = frameY + frameHeight - 54;
        group.appendChild(createSvgElement('rect', {
          x: String(frameX + 12),
          y: String(overlayY),
          width: String(Math.max(180, frameWidth - 24)),
          height: '40',
          rx: '14',
          class: 'modal-gallery-overlay'
        }));
        const stageLines = splitText(String(photo && photo.stage ? photo.stage : item.stage || ''), Math.max(20, Math.floor((frameWidth - 110) / 6.4)), 2);
        appendTextLines(group, stageLines, frameX + 26, overlayY + 16, 'modal-gallery-stage', 14);

        const updatedBadge = createSvgElement('text', {
          x: String(frameX + frameWidth - 20),
          y: String(frameY + frameHeight + 24),
          class: 'modal-photo-date'
        });
        updatedBadge.textContent = `Обновлено: ${photo && photo.updated_at ? photo.updated_at : '—'}`;
        group.appendChild(updatedBadge);

        const captionLines = splitText(
          String(photo && photo.caption ? photo.caption : item.locality || 'Фото объекта'),
          Math.max(26, Math.floor((frameWidth - 130) / 7.1)),
          2
        );
        appendTextLines(group, captionLines, frameX + 2, frameY + frameHeight + 22, 'modal-photo-caption', 16);

        if (photos.length > 1) {
          appendSliderButton(group, -1, frameX + 28, frameY + (frameHeight / 2), 'Предыдущее фото');
          appendSliderButton(group, 1, frameX + frameWidth - 28, frameY + (frameHeight / 2), 'Следующее фото');
          const dotsGroup = createSvgElement('g', { transform: `translate(${frameX + frameWidth - (photos.length * 16)} ${frameY + frameHeight + 42})` });
          photos.forEach(function (_entry, index) {
            const dot = createSvgElement('circle', {
              cx: String(index * 14),
              cy: '0',
              r: index === activeModalPhotoIndex ? '4.6' : '3.1',
              class: index === activeModalPhotoIndex ? 'modal-slider-dot is-active' : 'modal-slider-dot'
            });
            dotsGroup.appendChild(dot);
          });
          group.appendChild(dotsGroup);
        }

        parent.appendChild(group);
      }

      function updateDistrictFilter() {
        districtFilterLabel.textContent = activeDistrict || 'Все районы';
        districtFilterHint.textContent = activeDistrict ? 'снять' : '';
        updatePanelSectionSummaries();
      }

      function polarPoint(radius, angleDegrees) {
        const radians = ((angleDegrees - 90) * Math.PI) / 180;
        return {
          x: Number((Math.cos(radians) * radius).toFixed(2)),
          y: Number((Math.sin(radians) * radius).toFixed(2))
        };
      }

      function donutSlicePath(outerRadius, innerRadius, startAngle, endAngle) {
        const sweep = Math.max(0, endAngle - startAngle);
        if (sweep <= 0) {
          return '';
        }

        if (sweep >= 359.999) {
          const outerStart = polarPoint(outerRadius, 0);
          const outerMid = polarPoint(outerRadius, 180);
          const innerStart = polarPoint(innerRadius, 0);
          const innerMid = polarPoint(innerRadius, 180);
          return [
            `M ${outerStart.x} ${outerStart.y}`,
            `A ${outerRadius} ${outerRadius} 0 1 1 ${outerMid.x} ${outerMid.y}`,
            `A ${outerRadius} ${outerRadius} 0 1 1 ${outerStart.x} ${outerStart.y}`,
            `L ${innerStart.x} ${innerStart.y}`,
            `A ${innerRadius} ${innerRadius} 0 1 0 ${innerMid.x} ${innerMid.y}`,
            `A ${innerRadius} ${innerRadius} 0 1 0 ${innerStart.x} ${innerStart.y}`,
            'Z'
          ].join(' ');
        }

        const largeArc = sweep > 180 ? 1 : 0;
        const outerStart = polarPoint(outerRadius, startAngle);
        const outerEnd = polarPoint(outerRadius, endAngle);
        const innerEnd = polarPoint(innerRadius, endAngle);
        const innerStart = polarPoint(innerRadius, startAngle);
        return [
          `M ${outerStart.x} ${outerStart.y}`,
          `A ${outerRadius} ${outerRadius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y}`,
          `L ${innerEnd.x} ${innerEnd.y}`,
          `A ${innerRadius} ${innerRadius} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y}`,
          'Z'
        ].join(' ');
      }

      function buildChartTitle(districtName, counts, total) {
        const lines = [`${districtName}: ${total} объектов`];
        chartCategoryOrder.forEach((category) => {
          const count = counts[category] || 0;
          if (count > 0) {
            lines.push(`${category}: ${count}`);
          }
        });
        if (lines.length === 1) {
          lines.push('Нет объектов по текущим фильтрам');
        }
        return lines.join('\n');
      }

      function renderObjectModal(item) {
        if (!modalContent || !item) {
          return;
        }

        clearNode(modalContent);
        const contentWidth = modalWidth - 64;
        const compact = modalWidth < 820;
        const headerSafeRight = compact ? 104 : 116;
        const headerWidth = Math.max(240, contentWidth - headerSafeRight);
        const titleLimit = Math.max(compact ? 30 : 38, Math.floor(headerWidth / (compact ? 7.0 : 7.6)));
        const titleFontSize = compact ? 24 : 28;
        const titleLineHeight = compact ? 26 : 30;
        const subtitleLimit = Math.max(compact ? 34 : 42, Math.floor(headerWidth / 6.8));
        const galleryHeight = compact ? 386 : 374;
        const infoColumns = contentWidth < 640 ? 1 : 2;
        const infoGap = 14;
        const infoWidth = infoColumns === 1 ? contentWidth : Math.floor((contentWidth - infoGap) / 2);
        const statusColor = statusColors[item.status] || '#6b7280';
        const titleLines = splitText(item.name, titleLimit, compact ? 3 : 2);
        const titleBottom = 12 + ((Math.max(titleLines.length, 1) - 1) * titleLineHeight);
        appendTextLines(
          modalContent,
          titleLines,
          0,
          12,
          'modal-title',
          titleLineHeight,
          compact ? { style: `font-size:${titleFontSize}px` } : null
        );
        const subtitleLines = splitText(`${item.category} · ${item.locality} · ${item.district}`, subtitleLimit, 2);
        const subtitleStartY = titleBottom + 24;
        appendTextLines(modalContent, subtitleLines, 0, subtitleStartY, 'modal-subtitle', 16);

        const badgeWidth = Math.max(96, (String(item.status || '').length * 8) + 28);
        const badgeLeft = Math.max(0, headerWidth - badgeWidth);
        modalContent.appendChild(createSvgElement('rect', {
          x: String(badgeLeft),
          y: '0',
          width: String(badgeWidth),
          height: '28',
          rx: '14',
          fill: statusColor,
          'fill-opacity': '0.14',
          stroke: statusColor,
          'stroke-opacity': '0.32'
        }));
        const badgeText = createSvgElement('text', {
          x: String(badgeLeft + (badgeWidth / 2)),
          y: '18',
          class: 'modal-status-badge-text',
          fill: statusColor
        });
        badgeText.textContent = item.status;
        modalContent.appendChild(badgeText);

        const galleryY = subtitleStartY + ((Math.max(subtitleLines.length, 1) - 1) * 16) + 22;
        appendModalPhotoSlider(modalContent, item, 0, galleryY, contentWidth, galleryHeight);

        const progressY = galleryY + galleryHeight + 18;
        modalContent.appendChild(createSvgElement('rect', {
          x: '0',
          y: String(progressY),
          width: String(contentWidth),
          height: '88',
          rx: '20',
          class: 'modal-stat-shell'
        }));
        const progressTitle = createSvgElement('text', { x: '18', y: String(progressY + 24), class: 'modal-section-title' });
        progressTitle.textContent = 'Прогресс и сроки';
        modalContent.appendChild(progressTitle);
        const progressTrackWidth = Math.max(220, contentWidth - 168);
        modalContent.appendChild(createSvgElement('rect', {
          x: '18',
          y: String(progressY + 42),
          width: String(progressTrackWidth),
          height: '14',
          rx: '7',
          class: 'modal-progress-track'
        }));
        modalContent.appendChild(createSvgElement('rect', {
          x: '18',
          y: String(progressY + 42),
          width: String(Math.max(16, (progressTrackWidth * (Number(item.progress || 0) / 100)))),
          height: '14',
          rx: '7',
          class: 'modal-progress-bar'
        }));
        const progressValue = createSvgElement('text', {
          x: String(contentWidth - 18),
          y: String(progressY + 28),
          class: 'modal-progress-value'
        });
        progressValue.textContent = `${item.progress || 0}%`;
        modalContent.appendChild(progressValue);
        const progressNote = createSvgElement('text', { x: '18', y: String(progressY + 72), class: 'modal-progress-note' });
        progressNote.textContent = `${item.start_date} → ${item.deadline}`;
        modalContent.appendChild(progressNote);

        const summaryY = progressY + 118;
        const summaryTitle = createSvgElement('text', { x: '0', y: String(summaryY), class: 'modal-section-title' });
        summaryTitle.textContent = 'Описание объекта';
        modalContent.appendChild(summaryTitle);
        const summaryLines = splitText(item.description || '', compact ? 82 : 112, 3);
        appendTextLines(modalContent, summaryLines, 0, summaryY + 22, 'modal-body', 18);

        const infoStartY = summaryY + 22 + (Math.max(summaryLines.length, 1) * 18) + 24;
        const infoPairs = [
          ['Срок завершения', item.deadline || '—'],
          ['Ответственный', item.responsible || '—'],
          ['Подрядчик', item.contractor || '—'],
          ['Заказчик', item.customer || '—'],
          ['Бюджет', item.budget || '—'],
          ['Обновлено', item.updated_at || '—'],
        ];
        infoPairs.forEach((pair, index) => {
          const column = infoColumns === 1 ? 0 : index % 2;
          const row = infoColumns === 1 ? index : Math.floor(index / 2);
          const x = column * (infoWidth + infoGap);
          const y = infoStartY + (row * 80);
          appendModalInfoCard(modalContent, pair[0], pair[1], x, y, infoWidth);
        });

        const afterInfoY = infoStartY + (Math.ceil(infoPairs.length / infoColumns) * 80);
        const controlTitle = createSvgElement('text', { x: '0', y: String(afterInfoY + 6), class: 'modal-section-title' });
        controlTitle.textContent = 'Контроль и теги';
        modalContent.appendChild(controlTitle);

        const riskLines = splitText(`Куратор: ${item.supervisor || '—'}. ${item.risk || ''}`, compact ? 82 : 108, 2);
        appendTextLines(modalContent, riskLines, 0, afterInfoY + 28, 'modal-caption', 16);
        appendModalTags(modalContent, item.tags || [], 0, afterInfoY + 48, contentWidth, item);
      }

      function closeObjectModal() {
        activeModalObject = null;
        if (modalGroup) {
          modalGroup.classList.add('is-hidden');
          modalGroup.setAttribute('aria-hidden', 'true');
        }
      }

      function openObjectModal(item) {
        activeModalObject = item;
        activeModalPhotoIndex = 0;
        if (modalGroup) {
          modalGroup.classList.remove('is-hidden');
          modalGroup.setAttribute('aria-hidden', 'false');
        }
        layoutModal(getViewportWidth());
        renderObjectModal(item);
      }

      function renderDistrictCharts(visibleObjects) {
        const countsByDistrict = new Map();
        visibleObjects.forEach((item) => {
          if (!countsByDistrict.has(item.district)) {
            countsByDistrict.set(item.district, {});
          }
          const districtCounts = countsByDistrict.get(item.district);
          districtCounts[item.category] = (districtCounts[item.category] || 0) + 1;
        });

        districtChartSlots.forEach((slot) => {
          clearNode(slot);
          const districtName = slot.getAttribute('data-district') || '';
          const radius = Number(slot.getAttribute('data-radius') || '20') || 20;
          const innerRadius = Math.max(8.5, radius * 0.52);
          const counts = countsByDistrict.get(districtName) || {};
          const total = chartCategoryOrder.reduce((sum, category) => sum + (counts[category] || 0), 0);

          slot.classList.toggle('is-empty', total === 0);
          slot.classList.toggle('is-muted', Boolean(activeDistrict && activeDistrict !== districtName));
          slot.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: String(radius), class: 'district-chart-base' }));

          if (total > 0) {
            let startAngle = 0;
            chartCategoryOrder.forEach((category) => {
              const count = counts[category] || 0;
              if (!count) {
                return;
              }
              const endAngle = startAngle + ((count / total) * 360);
              const segmentPath = donutSlicePath(radius, innerRadius, startAngle, endAngle);
              if (segmentPath) {
                slot.appendChild(createSvgElement('path', {
                  d: segmentPath,
                  fill: chartCategoryColors[category] || '#94a3b8',
                  class: 'district-chart-segment'
                }));
              }
              startAngle = endAngle;
            });
          }

          slot.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: String(Math.max(6.5, innerRadius - 1.1)), class: 'district-chart-core' }));
          const totalLabel = createSvgElement('text', { x: '0', y: '2', class: 'district-chart-total' });
          totalLabel.textContent = String(total);
          slot.appendChild(totalLabel);
          const titleNode = document.createElementNS(svgNs, 'title');
          titleNode.textContent = buildChartTitle(districtName, counts, total);
          slot.appendChild(titleNode);
        });
      }

      function layoutLegend(viewportWidth) {
        if (
          !legendPanel
          || !legendSurface
          || !legendChartKey
          || !legendPresets
          || !legendTitle
          || !legendNote
          || !legendPresetsTitle
        ) {
          return;
        }

        const ultraWide = viewportWidth >= 1860;
        const wide = viewportWidth >= 1600;
        const compact = viewportWidth < 1500;
        const singleColumn = !ultraWide;
        const ultraCompact = viewportWidth < 1100;
        const edgeMargin = 0;
        const topMargin = compact ? 16 : 10;
        const panelWidth = ultraWide ? 368 : wide ? 320 : 286;
        const columns = singleColumn ? 1 : 2;
        const gap = singleColumn ? 0 : 12;
        const paddingX = 16;
        const presetColumns = ultraCompact ? 1 : 2;
        const presetGap = presetColumns === 1 ? 0 : 10;
        const presetStepY = presetColumns === 1 ? 30 : 32;
        const presetWidth = Math.floor((panelWidth - (paddingX * 2) - (presetGap * (presetColumns - 1))) / presetColumns);
        const keyColumns = ultraCompact ? 1 : 2;
        const keyStepX = keyColumns === 1 ? 0 : Math.floor((panelWidth - (paddingX * 2)) / keyColumns);
        const keyStepY = keyColumns === 1 ? 22 : 20;
        const rowGap = 8;
        const itemWidth = Math.floor((panelWidth - (paddingX * 2) - (gap * (columns - 1))) / columns);
        const chartKeyEnabled = chartsLegendToggle ? !chartsLegendToggle.classList.contains('is-off') : true;
        const chartKeyVisible = chartKeyEnabled && viewportWidth >= 1680;
        const labelLimit = Math.max(
          singleColumn ? 18 : compact ? 13 : 16,
          Math.floor((itemWidth - 62) / (ultraCompact ? 5.6 : compact ? 5.8 : 6.1))
        );
        const maxLines = singleColumn ? 2 : 2;

        legendPanel.classList.toggle('is-compact', compact);
        legendTitle.setAttribute('x', String(paddingX));
        legendNote.setAttribute('x', String(paddingX));
        legendPresetsTitle.setAttribute('x', String(paddingX));
        legendCategoryChips.forEach((chip, index) => {
          const x = (index % keyColumns) * keyStepX;
          const y = Math.floor(index / keyColumns) * keyStepY;
          chip.setAttribute('transform', `translate(${x} ${y})`);
        });

        presetButtons.forEach((button, index) => {
          const x = (index % presetColumns) * (presetWidth + presetGap);
          const y = Math.floor(index / presetColumns) * presetStepY;
          button.setAttribute('transform', `translate(${x} ${y})`);
          const presetBg = button.querySelector('.legend-preset-bg');
          const presetText = button.querySelector('.legend-preset-text');
          if (presetBg) {
            presetBg.setAttribute('width', String(presetWidth));
          }
          if (presetText) {
            presetText.setAttribute('x', String(Math.round(presetWidth / 2)));
          }
        });

        const presetRows = Math.ceil(Math.max(presetButtons.length, 1) / presetColumns);
        const presetsTop = 70;
        const presetsHeight = (presetRows * presetStepY) - 6;
        legendPresets.setAttribute('transform', `translate(${paddingX} ${presetsTop})`);

        const keyRows = chartKeyVisible ? Math.ceil(Math.max(legendCategoryChips.length, 1) / keyColumns) : 0;
        const keyHeight = chartKeyVisible ? ((keyRows * keyStepY) - 2) : 0;
        const keyTop = presetsTop + presetsHeight + 12;
        const itemsTop = chartKeyVisible ? keyTop + keyHeight + 14 : keyTop + 2;
        const toggleLayouts = toggles.map((toggle) => {
          const label = toggle.getAttribute('data-label') || '';
          const lines = splitText(label, labelLimit, maxLines);
          const lineCount = Math.max(lines.length, 1);
          const toggleHeight = Math.max(singleColumn ? 36 : 38, 16 + (lineCount * 11));
          return { toggle, lines, toggleHeight };
        });
        const rowHeights = [];
        toggleLayouts.forEach((layout, index) => {
          const rowIndex = Math.floor(index / columns);
          rowHeights[rowIndex] = Math.max(rowHeights[rowIndex] || 0, layout.toggleHeight);
        });
        const rowOffsets = [];
        let cursorY = itemsTop;
        rowHeights.forEach((heightValue, index) => {
          rowOffsets[index] = cursorY;
          cursorY += heightValue + rowGap;
        });
        const panelHeight = cursorY - rowGap + 16;

        legendChartKey.setAttribute('transform', `translate(${paddingX} ${keyTop})`);
        legendChartKey.classList.toggle('is-hidden', !chartKeyVisible);
        legendSurface.setAttribute('width', String(panelWidth));
        legendSurface.setAttribute('height', String(panelHeight));
        activeLegendWidth = panelWidth;
        activeLegendHeight = panelHeight;

        toggleLayouts.forEach((layout, index) => {
          const { toggle, lines, toggleHeight } = layout;
          const x = paddingX + ((index % columns) * (itemWidth + gap));
          const y = rowOffsets[Math.floor(index / columns)] || itemsTop;
          toggle.setAttribute('transform', `translate(${x} ${y})`);
          const rowBg = toggle.querySelector('.legend-row-bg');
          const check = toggle.querySelector('.legend-check');
          const checkMark = toggle.querySelector('.legend-check-mark');
          const swatch = toggle.querySelector('.legend-swatch');
          const labelGroup = toggle.querySelector('.legend-label-group');
          if (rowBg) {
            rowBg.setAttribute('width', String(itemWidth));
            rowBg.setAttribute('height', String(toggleHeight));
          }
          if (check) {
            check.setAttribute('y', String(Math.round((toggleHeight - 12) / 2)));
          }
          if (checkMark) {
            const markTop = Math.round((toggleHeight - 8) / 2);
            checkMark.setAttribute('d', `M 12 ${markTop + 4} L 14.8 ${markTop + 6.8} L 19.5 ${markTop + 1}`);
          }
          if (swatch) {
            swatch.setAttribute('transform', `translate(31 ${Math.round(toggleHeight / 2)})`);
          }
          if (labelGroup) {
            clearNode(labelGroup);
            const startY = lines.length === 1
              ? Math.round(toggleHeight / 2) + 4
              : Math.max(14, Math.round((toggleHeight - ((lines.length - 1) * 11)) / 2));
            appendTextLines(labelGroup, lines, 48, startY, 'legend-item', 11);
          }
        });

        const panelY = topMargin;
        legendPanel.setAttribute('transform', `translate(${activeCanvasWidth - panelWidth - edgeMargin} ${panelY})`);
      }

      function layoutModal(viewportWidth) {
        if (!modalWindow || !modalSurface || !modalContent || !modalClose || !modalCloseBg || !modalCloseIcon) {
          return;
        }
        const compact = viewportWidth < 1100;
        modalWidth = compact ? 736 : 930;
        modalHeight = compact ? 980 : 960;
        const closeSize = compact ? 36 : 40;
        const closeInset = compact ? 18 : 22;
        const closeRadius = compact ? 13 : 14;
        const closePad = compact ? 11 : 13;
        const modalX = Math.round((activeCanvasWidth - modalWidth) / 2);
        const modalY = Math.round((activeCanvasHeight - modalHeight) / 2);
        modalWindow.setAttribute('transform', `translate(${modalX} ${modalY})`);
        modalSurface.setAttribute('width', String(modalWidth));
        modalSurface.setAttribute('height', String(modalHeight));
        modalContent.setAttribute('transform', 'translate(32 34)');
        modalCloseBg.setAttribute('width', String(closeSize));
        modalCloseBg.setAttribute('height', String(closeSize));
        modalCloseBg.setAttribute('rx', String(closeRadius));
        modalCloseIcon.setAttribute('d', `M ${closePad} ${closePad} L ${closeSize - closePad} ${closeSize - closePad} M ${closeSize - closePad} ${closePad} L ${closePad} ${closeSize - closePad}`);
        modalClose.setAttribute('transform', `translate(${modalWidth - closeSize - closeInset} ${closeInset})`);
        if (activeModalObject) {
          renderObjectModal(activeModalObject);
        }
      }

      function layoutCookieBanner(viewportWidth) {
        if (
          !cookieBannerWindow
          || !cookieBannerSurface
          || !cookieBannerCopy
          || !cookieBannerNote
          || !cookieAcceptBg
          || !cookieEssentialBg
          || !cookieAcceptText
          || !cookieEssentialText
          || !cookieAcceptButton
          || !cookieEssentialButton
        ) {
          return;
        }

        const narrow = viewportWidth < 920;
        const bannerWidth = narrow ? 354 : viewportWidth < 1340 ? 436 : 520;
        const bannerHeight = narrow ? 148 : 112;
        const actionGap = narrow ? 0 : 12;
        const actionWidth = narrow ? bannerWidth - 36 : Math.floor((bannerWidth - 48 - actionGap) / 2);
        const buttonY = narrow ? 104 : 76;
        const bannerX = Math.round((activeCanvasWidth - bannerWidth) / 2);
        const bannerY = activeCanvasHeight - bannerHeight - 18;

        cookieBannerSurface.setAttribute('width', String(bannerWidth));
        cookieBannerSurface.setAttribute('height', String(bannerHeight));
        cookieBannerCopy.setAttribute('y', narrow ? '46' : '48');
        cookieBannerNote.setAttribute('y', narrow ? '64' : '64');

        cookieAcceptBg.setAttribute('width', String(actionWidth));
        cookieEssentialBg.setAttribute('width', String(actionWidth));
        cookieAcceptText.setAttribute('x', String(Math.round(actionWidth / 2)));
        cookieEssentialText.setAttribute('x', String(Math.round(actionWidth / 2)));
        cookieAcceptButton.setAttribute('transform', `translate(18 ${buttonY})`);
        cookieEssentialButton.setAttribute('transform', `translate(${narrow ? 18 : 18 + actionWidth + actionGap} ${narrow ? buttonY + 34 : buttonY})`);
        cookieBannerWindow.setAttribute('transform', `translate(${bannerX} ${bannerY})`);
      }

      function layoutPanelSections(viewportWidth) {
        const sectionLeft = 22;
        const sectionGap = viewportWidth < 860 ? 18 : 22;
        const accordionHeaderHeight = 34;
        const accordionBodyOffset = 44;
        const cardsViewportTop = 30;
        const bottomPadding = 24;
        const districtSectionHeight = 46;
        let y = 98;

        setTranslate(sectionCategory, sectionLeft, y);
        if (sectionCategoryBody) {
          setTranslate(sectionCategoryBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.category ? estimateFilterGroupHeight(currentCategoryOptionsCount) + 10 : 0) + sectionGap;

        setTranslate(sectionStatus, sectionLeft, y);
        if (sectionStatusBody) {
          setTranslate(sectionStatusBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.status ? estimateFilterGroupHeight(currentStatusOptionsCount) + 10 : 0) + sectionGap;

        setTranslate(sectionDistrict, sectionLeft, y);
        if (sectionDistrictBody) {
          setTranslate(sectionDistrictBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.district ? districtSectionHeight + 10 : 0) + sectionGap;

        setTranslate(sectionCards, sectionLeft, y);
        cardsPanelHeight = Math.max(210, activePanelHeight - y - cardsViewportTop - bottomPadding);
        cardsViewportHeight = Math.max(154, cardsPanelHeight - 24);
        if (cardsViewportBg) {
          cardsViewportBg.setAttribute('height', String(cardsPanelHeight));
        }
        if (cardsViewportClipRect) {
          cardsViewportClipRect.setAttribute('width', String(activeCardsViewportWidth));
          cardsViewportClipRect.setAttribute('height', String(cardsViewportHeight));
        }
        if (cardsScrollTrack) {
          cardsScrollTrack.setAttribute('height', String(cardsViewportHeight));
        }
      }

      function applyResponsiveLayout() {
        const viewport = getViewportRect();
        const viewportWidth = viewport.width;
        syncCanvas(viewport);
        layoutLeftPanel(viewportWidth);
        renderFilters();
        layoutPanelSections(viewportWidth);
        layoutLegend(viewportWidth);
        renderCards();
        layoutMapStage(viewportWidth);
        layoutModal(viewportWidth);
        layoutCookieBanner(viewportWidth);
        updateCookieBannerVisibility();
      }

      function filterOptionMeta(kind, option) {
        if (option === 'Все') {
          return { icon: 'grid', color: '#5f6f7f' };
        }
        if (kind === 'category') {
          const palette = cardPalette(option);
          return { icon: palette.icon, color: palette.accent };
        }
        if (kind === 'status') {
          if (option === 'В работе') {
            return { icon: 'tool', color: '#d97706' };
          }
          if (option === 'План') {
            return { icon: 'calendar', color: '#2563eb' };
          }
          if (option === 'Завершен') {
            return { icon: 'check', color: '#15803d' };
          }
          if (option === 'Пауза') {
            return { icon: 'pause', color: '#b42318' };
          }
        }
        return { icon: 'grid', color: '#64748b' };
      }

      function renderFilterGroup(group, options, activeValue, setter, kind) {
        clearNode(group);
        const columns = activePanelInnerWidth < 332 ? 1 : 2;
        const columnGap = columns === 1 ? 0 : 12;
        const chipWidth = Math.floor((activePanelInnerWidth - columnGap) / columns);
        const columnWidth = chipWidth + columnGap;
        const rowHeight = 42;
        options.forEach((option, index) => {
          const meta = filterOptionMeta(kind, option);
          const x = (index % columns) * columnWidth;
          const y = Math.floor(index / columns) * rowHeight;
          const chip = createSvgElement('g', {
            transform: `translate(${x} ${y})`,
            class: `filter-chip ${activeValue === option ? 'is-active' : ''}`,
            tabindex: '0',
            role: 'button',
            'aria-pressed': activeValue === option ? 'true' : 'false'
          });
          chip.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(chipWidth), height: '30', rx: '13', class: 'filter-chip-bg' }));
          chip.appendChild(createSvgElement('circle', {
            cx: '16',
            cy: '15',
            r: '9',
            class: 'filter-chip-icon-bg',
            fill: meta.color,
            'fill-opacity': activeValue === option ? '0.22' : '0.14'
          }));
          appendMiniIcon(chip, meta.icon, 10, 9, activeValue === option ? '#ffffff' : meta.color, 12);
          const label = createSvgElement('text', { x: '30', y: '19', class: 'filter-chip-text' });
          label.textContent = truncateText(option, columns === 1 ? 24 : 16);
          chip.appendChild(label);
          chip.addEventListener('click', function () {
            setter(option);
          });
          chip.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              setter(option);
            }
          });
          group.appendChild(chip);
        });
      }

      function truncateText(value, limit) {
        if (!value) {
          return '';
        }
        return value.length > limit ? `${value.slice(0, Math.max(0, limit - 1))}…` : value;
      }

      function estimateFilterGroupHeight(optionsCount) {
        if (!optionsCount) {
          return 0;
        }
        const columns = activePanelInnerWidth < 332 ? 1 : 2;
        const rowHeight = 42;
        const chipHeight = 30;
        const rows = Math.max(1, Math.ceil(optionsCount / columns));
        return chipHeight + ((rows - 1) * rowHeight);
      }

      function panelSectionRegistry() {
        return {
          category: {
            header: sectionCategoryHeader,
            headerBg: sectionCategoryHeaderBg,
            summary: sectionCategorySummary,
            chevron: sectionCategoryChevron,
            body: sectionCategoryBody
          },
          status: {
            header: sectionStatusHeader,
            headerBg: sectionStatusHeaderBg,
            summary: sectionStatusSummary,
            chevron: sectionStatusChevron,
            body: sectionStatusBody
          },
          district: {
            header: sectionDistrictHeader,
            headerBg: sectionDistrictHeaderBg,
            summary: sectionDistrictSummary,
            chevron: sectionDistrictChevron,
            body: sectionDistrictBody
          }
        };
      }

      function sectionSummaryLabel(sectionKey) {
        if (sectionKey === 'category') {
          return truncateText(activeCategory || 'Все', 18);
        }
        if (sectionKey === 'status') {
          return truncateText(activeStatus || 'Все', 18);
        }
        return truncateText(activeDistrict || 'Все районы', 20);
      }

      function syncPanelSectionState(sectionKey) {
        const section = panelSectionRegistry()[sectionKey];
        if (!section) {
          return;
        }
        const expanded = Boolean(sectionExpandedState[sectionKey]);
        if (section.body) {
          section.body.classList.toggle('is-hidden', !expanded);
        }
        if (section.header) {
          section.header.classList.toggle('is-open', expanded);
          section.header.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        }
        if (section.summary) {
          section.summary.textContent = sectionSummaryLabel(sectionKey);
        }
        if (section.chevron) {
          const chevronX = Math.max(0, activePanelInnerWidth - 20);
          const chevronY = 14;
          const rotation = expanded ? 180 : 0;
          section.chevron.setAttribute('transform', `translate(${chevronX} ${chevronY}) rotate(${rotation} 6 3)`);
        }
      }

      function updatePanelSectionSummaries() {
        ['category', 'status', 'district'].forEach(function (sectionKey) {
          syncPanelSectionState(sectionKey);
        });
      }

      function togglePanelSection(sectionKey) {
        sectionExpandedState[sectionKey] = !sectionExpandedState[sectionKey];
        syncPanelSectionState(sectionKey);
        applyResponsiveLayout();
        persistInterfacePrefs();
      }

      function cardPalette(category) {
        if (category === 'Образование') {
          return {
            bg: '#e8f1ff',
            accent: '#2563eb',
            accentDeep: '#1d4ed8',
            glow: '#93c5fd',
            soft: '#dbeafe',
            text: '#1d4ed8',
            short: 'ОБР',
            icon: 'book'
          };
        }
        if (category === 'Здравоохранение') {
          return {
            bg: '#dcfce7',
            accent: '#16a34a',
            accentDeep: '#15803d',
            glow: '#86efac',
            soft: '#bbf7d0',
            text: '#166534',
            short: 'МЕД',
            icon: 'cross'
          };
        }
        if (category === 'ЖКХ') {
          return {
            bg: '#fff1cf',
            accent: '#f59e0b',
            accentDeep: '#d97706',
            glow: '#fdba74',
            soft: '#fde68a',
            text: '#92400e',
            short: 'ЖКХ',
            icon: 'grid'
          };
        }
        return {
          bg: '#ffe4ef',
          accent: '#ec4899',
          accentDeep: '#db2777',
          glow: '#f9a8d4',
          soft: '#fbcfe8',
          text: '#9d174d',
          short: 'КУЛЬТ',
          icon: 'star'
        };
      }

      function cardVisibleTags(item) {
        const locality = String(item && item.locality ? item.locality : '').toLowerCase();
        const district = String(item && item.district ? item.district : '').toLowerCase();
        const excluded = new Set(['еао', 'соцобъект', 'объект', 'регион']);
        const selected = [];
        (item && Array.isArray(item.tags) ? item.tags : []).forEach(function (tag) {
          const value = String(tag || '').trim();
          const normalized = value.toLowerCase();
          if (
            !value
            || excluded.has(normalized)
            || normalized === locality
            || normalized === district
            || selected.includes(value)
          ) {
            return;
          }
          selected.push(value);
        });
        if (!selected.length && item && item.category) {
          selected.push(String(item.category));
        }
        return selected.slice(0, 2);
      }

      function appendCardThumbnail(card, item, x, y, size) {
        appendPreviewArtwork(card, item, x, y, size, true);
      }

      function filteredObjects() {
        return repairObjects.filter((item) => {
          const categoryMatches = activeCategory === 'Все' || item.category === activeCategory;
          const statusMatches = activeStatus === 'Все' || item.status === activeStatus;
          const districtMatches = !activeDistrict || item.district === activeDistrict;
          return categoryMatches && statusMatches && districtMatches;
        });
      }

      function getCardLayout(cardWidth) {
        const narrow = cardWidth < 320;
        const outerPadding = narrow ? 14 : 16;
        const thumbSize = narrow ? 94 : 106;
        const thumbX = outerPadding;
        const thumbY = outerPadding + 2;
        const textX = thumbX + thumbSize + (narrow ? 14 : 16);
        const contentWidth = Math.max(126, cardWidth - textX - outerPadding);
        return {
          narrow,
          outerPadding,
          thumbSize,
          thumbX,
          thumbY,
          textX,
          contentWidth,
          titleStartY: narrow ? 30 : 32,
          titleLineHeight: narrow ? 17 : 18,
          metaGap: 18,
          metaLineHeight: 14,
          footerHeight: 24,
          cardGap: 14,
          minHeight: narrow ? 188 : 196
        };
      }

      function buildCardMetric(item, cardWidth, cardLayout) {
        const palette = cardPalette(item.category);
        const statusColor = statusColors[item.status] || '#6b7280';
        const badgeWidth = Math.max(84, (item.status.length * (cardLayout.narrow ? 6.9 : 7.3)) + 28);
        const badgeLeft = cardWidth - badgeWidth - cardLayout.outerPadding;
        const titleLimit = Math.max(14, Math.floor((badgeLeft - cardLayout.textX - 12) / (cardLayout.narrow ? 6.15 : 6.55)));
        const titleLines = splitText(item.name, titleLimit, cardLayout.narrow ? 3 : 2);
        const titleFontSize = cardLayout.narrow ? 15 : 16;
        const titleLineHeight = cardLayout.narrow ? 16 : cardLayout.titleLineHeight;
        const titleBlockBottom = cardLayout.titleStartY + ((Math.max(titleLines.length, 1) - 1) * titleLineHeight);
        const meta1Y = titleBlockBottom + 6;
        const locationLimit = Math.max(18, Math.floor((cardLayout.contentWidth - 18) / (cardLayout.narrow ? 5.6 : 6.0)));
        const locationLines = splitText(`${item.locality} · ${item.district}`, locationLimit, cardLayout.narrow ? 2 : 1);
        const locationBlockBottom = meta1Y + ((Math.max(locationLines.length, 1) - 1) * cardLayout.metaLineHeight);
        const stageLimit = Math.max(18, Math.floor((cardLayout.contentWidth - 18) / (cardLayout.narrow ? 5.5 : 5.9)));
        const stageStartY = locationBlockBottom + cardLayout.metaGap;
        const stageLines = splitText(item.stage, stageLimit, cardLayout.narrow ? 3 : 2);
        const stageBlockBottom = stageStartY + ((Math.max(stageLines.length, 1) - 1) * cardLayout.metaLineHeight);
        const cardTags = cardVisibleTags(item);
        const tagsY = stageBlockBottom + 18;
        const tagLayout = measureTagChipLayout(cardTags, cardLayout.contentWidth, {
          item,
          compact: true,
          limit: 2,
          wrap: true,
          maxRows: 1
        });
        const footerY = tagsY + Math.max(tagLayout.height, 0) + 18;
        const cardHeight = Math.max(
          cardLayout.minHeight,
          footerY + cardLayout.footerHeight + cardLayout.outerPadding,
          cardLayout.thumbY + cardLayout.thumbSize + cardLayout.outerPadding
        );
        return {
          item,
          palette,
          statusColor,
          badgeWidth,
          badgeLeft,
          titleLines,
          titleFontSize,
          titleLineHeight,
          meta1Y,
          locationLines,
          stageStartY,
          stageLines,
          cardTags,
          tagsY,
          tagLayout,
          footerY,
          cardHeight,
          offsetY: 0
        };
      }

      function renderCards() {
        const visibleObjects = filteredObjects();
        const cardWidth = activeCardsViewportWidth;
        const cardLayout = getCardLayout(cardWidth);
        clearNode(cardsContainer);
        cardsCounter.textContent = `${visibleObjects.length} шт.`;
        renderDistrictCharts(visibleObjects);

        if (!visibleObjects.length) {
          cardsContentHeight = 0;
          cardsScrollMax = 0;
          cardsScrollTop = 0;
          const emptyState = createSvgElement('g', { transform: 'translate(0 0)' });
          emptyState.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: '96', rx: '18', class: 'card-bg' }));
          const emptyTitle = createSvgElement('text', { x: '18', y: '34', class: 'card-title' });
          emptyTitle.textContent = 'Нет объектов по текущим фильтрам';
          emptyState.appendChild(emptyTitle);
          const emptyMeta = createSvgElement('text', { x: '18', y: '58', class: 'card-meta' });
          emptyMeta.textContent = 'Смените статус, категорию или снимите районный фильтр.';
          emptyState.appendChild(emptyMeta);
          cardsContainer.appendChild(emptyState);
          syncCardsScrollThumb();
          return;
        }

        const cardMetrics = visibleObjects.map((item) => buildCardMetric(item, cardWidth, cardLayout));
        let totalHeight = 0;
        cardMetrics.forEach((metric, index) => {
          metric.offsetY = totalHeight;
          totalHeight += metric.cardHeight + (index === cardMetrics.length - 1 ? 0 : cardLayout.cardGap);
        });
        cardsContentHeight = totalHeight;
        cardsScrollMax = Math.max(0, cardsContentHeight - cardsViewportHeight);
        cardsScrollTop = clampCardsScroll(cardsScrollTop);

        cardMetrics.forEach((metric) => {
          const top = metric.offsetY - cardsScrollTop;
          const bottom = top + metric.cardHeight;
          if (bottom < -12 || top > cardsViewportHeight + 12) {
            return;
          }

          const {
            item,
            palette,
            statusColor,
            badgeWidth,
            badgeLeft,
            titleLines,
            titleFontSize,
            titleLineHeight,
            meta1Y,
            locationLines,
            stageStartY,
            stageLines,
            cardTags,
            tagsY,
            tagLayout,
            footerY,
            cardHeight
          } = metric;

          const card = createSvgElement('g', {
            transform: `translate(0 ${top})`,
            class: 'object-card',
            tabindex: '0',
            role: 'button',
            'aria-label': `Открыть карточку объекта ${item.name}`
          });
          card.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: String(cardHeight), rx: '20', class: 'card-bg' }));
          card.appendChild(createSvgElement('rect', {
            x: '0',
            y: '0',
            width: '8',
            height: String(cardHeight),
            rx: '20',
            fill: palette.accent
          }));
          card.appendChild(createSvgElement('rect', {
            x: '10',
            y: '10',
            width: String(cardWidth - 20),
            height: String(cardHeight - 20),
            rx: '18',
            class: 'card-inner-shell'
          }));
          appendCardThumbnail(card, item, cardLayout.thumbX, cardLayout.thumbY, cardLayout.thumbSize);

          appendTextLines(
            card,
            titleLines,
            cardLayout.textX,
            cardLayout.titleStartY,
            'card-title',
            titleLineHeight,
            titleFontSize !== 16 ? { style: `font-size:${titleFontSize}px` } : null
          );

          appendMiniIcon(card, 'pin', cardLayout.textX, meta1Y - 10, '#7f8b99', 10);
          appendTextLines(card, locationLines, cardLayout.textX + 16, meta1Y, 'card-meta', cardLayout.metaLineHeight);

          appendMiniIcon(card, palette.icon, cardLayout.textX, stageStartY - 10, palette.accent, 10);
          appendTextLines(card, stageLines, cardLayout.textX + 16, stageStartY, 'card-meta subtle', cardLayout.metaLineHeight);

          card.appendChild(createSvgElement('rect', {
            x: String(badgeLeft),
            y: '18',
            width: String(badgeWidth),
            height: '24',
            rx: '12',
            fill: statusColor,
            'fill-opacity': '0.14',
            stroke: statusColor,
            'stroke-opacity': '0.42'
          }));
          const badgeText = createSvgElement('text', {
            x: String(badgeLeft + (badgeWidth / 2)),
            y: '34',
            class: 'status-badge-text',
            fill: statusColor
          });
          badgeText.textContent = item.status;
          card.appendChild(badgeText);

          appendTagChips(card, cardTags, cardLayout.textX, tagsY, cardLayout.contentWidth, {
            item,
            compact: true,
            limit: 2,
            wrap: true,
            maxRows: 1,
            layout: tagLayout
          });

          card.appendChild(createSvgElement('line', {
            x1: String(cardLayout.textX),
            y1: String(footerY - 10),
            x2: String(cardWidth - cardLayout.outerPadding),
            y2: String(footerY - 10),
            stroke: '#dde5ee',
            'stroke-width': '1'
          }));

          appendMiniIcon(card, 'calendar', cardLayout.textX, footerY, '#6f7f90', 10);
          const yearText = createSvgElement('text', { x: String(cardLayout.textX + 16), y: String(footerY + 9), class: 'card-footer-text' });
          yearText.textContent = `Период ${item.year}`;
          card.appendChild(yearText);

          const progressWidth = 62;
          card.appendChild(createSvgElement('rect', {
            x: String(cardWidth - progressWidth - cardLayout.outerPadding),
            y: String(footerY - 5),
            width: String(progressWidth),
            height: '24',
            rx: '12',
            fill: palette.accentDeep
          }));
          const progressText = createSvgElement('text', {
            x: String(cardWidth - (progressWidth / 2) - cardLayout.outerPadding),
            y: String(footerY + 11),
            class: 'card-footer-pill-text'
          });
          progressText.textContent = `${item.progress || 0}%`;
          card.appendChild(progressText);

          card.addEventListener('click', function () {
            openObjectModal(item);
          });
          card.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              openObjectModal(item);
            }
          });

          cardsContainer.appendChild(card);
        });

        visibleCardLimit = Math.max(1, visibleObjects.length);
        syncCardsScrollThumb();
      }

      function renderFilters() {
        const categories = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.category))));
        const statuses = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.status))));
        currentCategoryOptionsCount = categories.length;
        currentStatusOptionsCount = statuses.length;
        renderFilterGroup(categoryGroup, categories, activeCategory, function (option) {
          activeCategory = option;
          cardsScrollTop = 0;
          applyResponsiveLayout();
          persistInterfacePrefs();
        }, 'category');
        renderFilterGroup(statusGroup, statuses, activeStatus, function (option) {
          activeStatus = option;
          cardsScrollTop = 0;
          applyResponsiveLayout();
          persistInterfacePrefs();
        }, 'status');
        updatePanelSectionSummaries();
      }

      [
        ['category', sectionCategoryHeader],
        ['status', sectionStatusHeader],
        ['district', sectionDistrictHeader]
      ].forEach(function (entry) {
        const sectionKey = entry[0];
        const header = entry[1];
        if (!header) {
          return;
        }
        header.addEventListener('click', function () {
          togglePanelSection(sectionKey);
        });
        header.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            togglePanelSection(sectionKey);
          }
        });
      });

      zones.forEach((zone) => {
        zone.addEventListener('click', function () {
          activate(zone);
        });
      });

      if (pageBackground) {
        pageBackground.addEventListener('click', function () {
          clearActiveZone();
        });
      }

      if (districtFilterHint) {
        districtFilterHint.addEventListener('click', function () {
          clearActiveZone();
        });
        districtFilterHint.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            clearActiveZone();
          }
        });
      }

      [cardsViewportBg, cardsScrollViewport].forEach((node) => {
        if (!node) {
          return;
        }
        node.addEventListener('wheel', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          event.preventDefault();
          scrollCardsBy(event.deltaY);
        }, { passive: false });
      });

      if (cardsScrollTrack) {
        cardsScrollTrack.addEventListener('click', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          const rect = cardsScrollTrack.getBoundingClientRect();
          const ratio = Math.max(0, Math.min(1, (event.clientY - rect.top) / Math.max(1, rect.height)));
          setCardsScroll(ratio * cardsScrollMax, true);
        });
      }

      if (cardsScrollThumb) {
        cardsScrollThumb.addEventListener('mousedown', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          event.preventDefault();
          isDraggingCardsScroll = true;
          const thumbRect = cardsScrollThumb.getBoundingClientRect();
          cardsDragOffset = event.clientY - thumbRect.top;
        });
      }

      if (modalBackdrop) {
        modalBackdrop.addEventListener('click', function () {
          closeObjectModal();
        });
      }

      if (modalClose) {
        modalClose.addEventListener('click', function () {
          closeObjectModal();
        });
        modalClose.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            closeObjectModal();
          }
        });
      }

      presetButtons.forEach((button) => {
        const presetName = button.getAttribute('data-preset') || '';
        button.addEventListener('click', function () {
          applyLegendPreset(presetName);
          applyResponsiveLayout();
          persistInterfacePrefs();
        });
        button.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            applyLegendPreset(presetName);
            applyResponsiveLayout();
            persistInterfacePrefs();
          }
        });
      });

      toggles.forEach((toggle) => {
        toggle.addEventListener('click', function () {
          setToggleState(toggle, toggle.classList.contains('is-off'));
          activeLegendPreset = null;
          syncPresetButtons();
          applyResponsiveLayout();
          persistInterfacePrefs();
        });
        toggle.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setToggleState(toggle, toggle.classList.contains('is-off'));
            activeLegendPreset = null;
            syncPresetButtons();
            applyResponsiveLayout();
            persistInterfacePrefs();
          }
        });
      });

      if (cookieAcceptButton) {
        cookieAcceptButton.addEventListener('click', function () {
          cookieConsentMode = 'accepted';
          setCookie(consentCookieName, cookieConsentMode, 180);
          persistInterfacePrefs();
          updateCookieBannerVisibility();
        });
        cookieAcceptButton.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            cookieConsentMode = 'accepted';
            setCookie(consentCookieName, cookieConsentMode, 180);
            persistInterfacePrefs();
            updateCookieBannerVisibility();
          }
        });
      }

      if (cookieEssentialButton) {
        cookieEssentialButton.addEventListener('click', function () {
          cookieConsentMode = 'essential';
          setCookie(consentCookieName, cookieConsentMode, 180);
          deleteCookie(prefsCookieName);
          updateCookieBannerVisibility();
        });
        cookieEssentialButton.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            cookieConsentMode = 'essential';
            setCookie(consentCookieName, cookieConsentMode, 180);
            deleteCookie(prefsCookieName);
            updateCookieBannerVisibility();
          }
        });
      }

      restoreInterfacePrefs();
      applyInitialLegendState();
      syncActiveDistrictOutline();
      updateDistrictFilter();
      syncPresetButtons();
      applyResponsiveLayout();
      window.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && activeModalObject) {
          closeObjectModal();
          return;
        }
        if (!activeModalObject) {
          return;
        }
        if (event.key === 'ArrowLeft') {
          event.preventDefault();
          setModalPhotoIndex(activeModalPhotoIndex - 1);
        }
        if (event.key === 'ArrowRight') {
          event.preventDefault();
          setModalPhotoIndex(activeModalPhotoIndex + 1);
        }
      });
      window.addEventListener('mousemove', function (event) {
        if (!isDraggingCardsScroll || !cardsScrollTrack || !cardsScrollThumb) {
          return;
        }
        const rect = cardsScrollTrack.getBoundingClientRect();
        const thumbHeight = Number(cardsScrollThumb.getAttribute('height') || '0') || 0;
        const travel = Math.max(1, rect.height - thumbHeight);
        const thumbY = Math.max(0, Math.min(travel, event.clientY - rect.top - cardsDragOffset));
        const ratio = thumbY / travel;
        setCardsScroll(ratio * cardsScrollMax, true);
      });
      window.addEventListener('mouseup', function () {
        isDraggingCardsScroll = false;
      });
      window.addEventListener('resize', applyResponsiveLayout);
    })();
  