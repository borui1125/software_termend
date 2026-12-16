/* ==========================================================================
   NCNU Management College — Shared Editorial UI, Drawer Navigation & Modals
   ========================================================================== */

(function () {
    const API_BASE = window.location.origin.includes('5000')
        ? ''
        : 'http://127.0.0.1:5000';

    function setUser(userObj) {
        localStorage.removeItem('user');
        localStorage.removeItem('currentUser');
        if (userObj) {
            sessionStorage.setItem('user', JSON.stringify(userObj));
        } else {
            sessionStorage.removeItem('user');
            sessionStorage.removeItem('currentUser');
        }
    }

    function getUser() {
        try {
            // 優先讀取分頁層級的 sessionStorage（關閉視窗即自動登出）
            let raw = sessionStorage.getItem('user') || sessionStorage.getItem('currentUser');

            // 相容處理：若 login.html 或 profile.html 寫入 localStorage，自動轉移至 sessionStorage 並清除永久儲存
            if (!raw) {
                const legacyRaw = localStorage.getItem('user') || localStorage.getItem('currentUser');
                if (legacyRaw) {
                    sessionStorage.setItem('user', legacyRaw);
                    localStorage.removeItem('user');
                    localStorage.removeItem('currentUser');
                    raw = legacyRaw;
                }
            }
            return raw ? JSON.parse(raw) : null;
        } catch (e) {
            return null;
        }
    }

    function logout() {
        sessionStorage.removeItem('user');
        sessionStorage.removeItem('currentUser');
        localStorage.removeItem('user');
        localStorage.removeItem('currentUser');
        window.location.href = 'login.html';
    }

    function ensureModalDOM() {
        if (document.getElementById('ed-global-modal')) return;
        const wrap = document.createElement('div');
        wrap.id = 'ed-global-modal';
        wrap.className = 'ed-modal-backdrop';
        wrap.innerHTML = `
            <div class="ed-modal-box" role="dialog" aria-modal="true">
                <div class="ed-modal-header">
                    <h3 class="ed-modal-title" id="ed-modal-title">系統提示</h3>
                </div>
                <div class="ed-modal-body" id="ed-modal-body"></div>
                <div class="ed-modal-footer" id="ed-modal-footer"></div>
            </div>
        `;
        document.body.appendChild(wrap);
    }

    function showAlert(message, title = '系統提示') {
        ensureModalDOM();
        return new Promise((resolve) => {
            const backdrop = document.getElementById('ed-global-modal');
            const titleEl = document.getElementById('ed-modal-title');
            const bodyEl = document.getElementById('ed-modal-body');
            const footerEl = document.getElementById('ed-modal-footer');

            titleEl.textContent = title;
            bodyEl.textContent = message;
            footerEl.innerHTML = `
                <button type="button" class="ed-btn ed-btn-primary" id="ed-modal-ok">我知道了</button>
            `;
            backdrop.classList.add('active');

            const okBtn = document.getElementById('ed-modal-ok');
            okBtn.focus();
            okBtn.onclick = () => {
                backdrop.classList.remove('active');
                resolve(true);
            };
        });
    }

    function showConfirm(message, title = '請確認操作') {
        ensureModalDOM();
        return new Promise((resolve) => {
            const backdrop = document.getElementById('ed-global-modal');
            const titleEl = document.getElementById('ed-modal-title');
            const bodyEl = document.getElementById('ed-modal-body');
            const footerEl = document.getElementById('ed-modal-footer');

            titleEl.textContent = title;
            bodyEl.textContent = message;
            footerEl.innerHTML = `
                <button type="button" class="ed-btn ed-btn-outline" id="ed-modal-cancel">取消</button>
                <button type="button" class="ed-btn ed-btn-gold" id="ed-modal-yes">確認</button>
            `;
            backdrop.classList.add('active');

            document.getElementById('ed-modal-cancel').onclick = () => {
                backdrop.classList.remove('active');
                resolve(false);
            };
            document.getElementById('ed-modal-yes').onclick = () => {
                backdrop.classList.remove('active');
                resolve(true);
            };
        });
    }

    function showPrompt(message, title = '請輸入內容', placeholder = '請在此輸入說明...') {
        ensureModalDOM();
        return new Promise((resolve) => {
            const backdrop = document.getElementById('ed-global-modal');
            const titleEl = document.getElementById('ed-modal-title');
            const bodyEl = document.getElementById('ed-modal-body');
            const footerEl = document.getElementById('ed-modal-footer');

            titleEl.textContent = title;
            bodyEl.innerHTML = `
                <p style="margin: 0 0 12px 0; line-height: 1.6;">${escapeHtml(message)}</p>
                <textarea id="ed-modal-prompt-input" rows="3"
                    placeholder="${escapeHtml(placeholder)}"
                    style="width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1.5px solid var(--ed-border, #E5DFD5); border-radius: 10px; font-size: 14px; font-family: inherit; resize: vertical; outline: none;"></textarea>
                <div id="ed-modal-prompt-error" style="color: #B43C34; font-size: 12.5px; margin-top: 6px; display: none;">請填寫退件原因後再送出。</div>
            `;
            footerEl.innerHTML = `
                <button type="button" class="ed-btn ed-btn-outline" id="ed-modal-cancel">取消</button>
                <button type="button" class="ed-btn ed-btn-gold" id="ed-modal-yes">確認退件</button>
            `;
            backdrop.classList.add('active');

            const inputEl = document.getElementById('ed-modal-prompt-input');
            const errorEl = document.getElementById('ed-modal-prompt-error');
            setTimeout(() => inputEl.focus(), 50);

            inputEl.addEventListener('input', () => {
                errorEl.style.display = 'none';
            });

            document.getElementById('ed-modal-cancel').onclick = () => {
                backdrop.classList.remove('active');
                resolve(null);
            };
            document.getElementById('ed-modal-yes').onclick = () => {
                const val = inputEl.value.trim();
                if (!val) {
                    errorEl.style.display = 'block';
                    inputEl.focus();
                    return;
                }
                backdrop.classList.remove('active');
                resolve(val);
            };
        });
    }

    function injectUserMenuStyles() {
        if (document.getElementById('ed-user-menu-styles')) return;
        const style = document.createElement('style');
        style.id = 'ed-user-menu-styles';
        style.textContent = `
            .ed-user-menu {
                position: relative;
                display: inline-flex;
                align-items: center;
                gap: 10px;
                padding: 4px 0;
            }
            .ed-user-greeting {
                font-size: 14.5px;
                font-weight: 500;
                color: var(--ed-ink, #1A1D24);
                letter-spacing: 0.02em;
                white-space: nowrap;
            }
            .ed-user-greeting strong {
                font-weight: 800;
                color: var(--ed-navy, #1B2A4A);
            }
            .ed-user-role-pill {
                font-size: 11px;
                font-weight: 700;
                padding: 2px 9px;
                border-radius: 999px;
                background-color: #F4EFE6;
                color: var(--ed-navy, #1B2A4A);
                border: 1px solid var(--ed-border, #E5DFD5);
                letter-spacing: 0.04em;
                white-space: nowrap;
            }
            .ed-avatar-trigger {
                position: relative;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                width: 40px;
                height: 40px;
                border-radius: 50%;
                cursor: pointer;
                border: 2px solid var(--ed-gold, #C59B27);
                background: linear-gradient(135deg, #1B2A4A 0%, #111B30 100%);
                box-shadow: 0 4px 12px rgba(27, 42, 74, 0.16);
                transition: transform 0.2s ease, box-shadow 0.2s ease;
                overflow: hidden;
                flex-shrink: 0;
            }
            .ed-user-menu:hover .ed-avatar-trigger,
            .ed-user-menu:focus-within .ed-avatar-trigger {
                transform: scale(1.05);
                box-shadow: 0 6px 16px rgba(27, 42, 74, 0.24);
            }
            .ed-avatar-img {
                width: 100%;
                height: 100%;
                object-fit: cover;
                display: block;
            }
            .ed-avatar-initial {
                color: var(--ed-gold-light, #E8D59E);
                font-size: 16px;
                font-weight: 800;
                text-transform: uppercase;
                user-select: none;
            }
            .ed-avatar-dropdown {
                position: absolute;
                top: calc(100% + 10px);
                right: 0;
                width: 210px;
                background-color: #FFFFFF;
                border: 1px solid var(--ed-border, #E5DFD5);
                border-radius: 14px;
                padding: 8px;
                box-shadow: 0 14px 34px rgba(17, 27, 48, 0.16);
                opacity: 0;
                visibility: hidden;
                transform: translateY(-6px);
                transition: opacity 0.2s ease, transform 0.2s ease, visibility 0.2s ease;
                z-index: 999;
            }
            .ed-avatar-dropdown::before {
                content: "";
                position: absolute;
                top: -12px;
                left: 0;
                right: 0;
                height: 12px;
                background: transparent;
            }
            .ed-user-menu:hover .ed-avatar-dropdown,
            .ed-user-menu:focus-within .ed-avatar-dropdown {
                opacity: 1;
                visibility: visible;
                transform: translateY(0);
            }
            .ed-dropdown-item {
                display: flex;
                align-items: center;
                gap: 10px;
                width: 100%;
                padding: 10px 12px;
                border: none;
                border-radius: 10px;
                background: transparent;
                color: var(--ed-ink, #1A1D24);
                font-size: 13.5px;
                font-weight: 600;
                text-decoration: none;
                text-align: left;
                cursor: pointer;
                transition: background-color 0.15s ease, color 0.15s ease;
                box-sizing: border-box;
            }
            .ed-dropdown-item:hover {
                background-color: #F4EFE6;
                color: var(--ed-navy, #1B2A4A);
            }
            .ed-dropdown-divider {
                height: 1px;
                background-color: var(--ed-border, #E5DFD5);
                margin: 6px 0;
            }
            .ed-dropdown-item.is-logout {
                color: #B43C34;
            }
            .ed-dropdown-item.is-logout:hover {
                background-color: #FDF0EF;
                color: #962D26;
            }
        `;
        document.head.appendChild(style);
    }

    function renderHeaderAuth() {
        const container = document.getElementById('home-auth-bar') || document.querySelector('.ed-masthead-right');
        if (!container) return;

        injectUserMenuStyles();
        const user = getUser();
        const currentPage = window.location.pathname.split('/').pop() || 'index.html';
        const isHome = currentPage === 'index.html';

        if (!user) {
            container.innerHTML = `
                ${!isHome ? '<a href="index.html" class="ed-btn ed-btn-outline ed-btn-sm">返回首頁</a>' : ''}
                <a href="login.html" class="ed-btn ed-btn-primary ed-btn-sm">登入 / 申請註冊</a>
            `;
            return;
        }

        const roleName = user.role || user.role_name || (user.role_id === 1 ? 'Admin' : user.role_id === 2 ? 'Teacher' : 'User');
        const initial = escapeHtml((user.username || 'U').charAt(0));
        const avatarHtml = user.avatar_url
            ? `<img src="${escapeHtml(user.avatar_url)}" alt="個人頭像" class="ed-avatar-img">`
            : `<span class="ed-avatar-initial">${initial}</span>`;

        const homeLinkHtml = !isHome
            ? `
                <a href="index.html" class="ed-dropdown-item">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path><polyline points="9 22 9 12 15 12 15 22"></polyline></svg>
                    <span>返回系統首頁</span>
                </a>
              `
            : '';

        container.innerHTML = `
            <div class="ed-user-menu">
                <span class="ed-user-greeting">您好，<strong>${escapeHtml(user.username)}</strong></span>
                <span class="ed-user-role-pill">${escapeHtml(roleName)}</span>
                <div class="ed-avatar-trigger" tabindex="0" aria-label="個人帳號選單">
                    ${avatarHtml}
                </div>
                <div class="ed-avatar-dropdown">
                    ${homeLinkHtml}
                    <a href="profile.html" class="ed-dropdown-item">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>
                        <span>帳號設定</span>
                    </a>
                    <div class="ed-dropdown-divider"></div>
                    <button type="button" class="ed-dropdown-item is-logout" id="ed-header-logout-btn">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path><polyline points="16 17 21 12 16 7"></polyline><line x1="21" y1="12" x2="9" y2="12"></line></svg>
                        <span>登出系統</span>
                    </button>
                </div>
            </div>
        `;

        const headerLogoutBtn = document.getElementById('ed-header-logout-btn');
        if (headerLogoutBtn) {
            headerLogoutBtn.addEventListener('click', async () => {
                const yes = await showConfirm('確定要登出目前帳號嗎？', '登出確認');
                if (yes) logout();
            });
        }
    }

    function renderNavigationDrawer() {
        if (document.getElementById('ed-nav-wrapper')) return;
        const user = getUser();
        const currentPage = window.location.pathname.split('/').pop() || 'index.html';

        const roleLabelMap = {
            Admin: '管理員',
            Teacher: '教師',
            User: '學生 / 教職員'
        };

        const userSection = user
            ? `
                <div class="ed-nav-user-pill">
                    <span><strong>${escapeHtml(user.username)}</strong></span>
                    <span class="ed-nav-role-badge">${roleLabelMap[user.role] || user.role}</span>
                </div>
              `
            : `
                <div class="ed-nav-user-pill">
                    <span>訪客瀏覽模式</span>
                    <span class="ed-nav-role-badge">未登入</span>
                </div>
              `;

        const adminItem = user && user.role_id === 1
            ? `
                <li>
                    <a href="admin_users.html" class="ed-nav-link ${currentPage === 'admin_users.html' ? 'active' : ''}">
                        <span>帳號審核與權限管理</span>
                        <span class="ed-nav-lock">ADMIN</span>
                    </a>
                </li>
              `
            : '';

        const authButtons = user
            ? `
                <a href="profile.html" class="ed-nav-link ${currentPage === 'profile.html' ? 'active' : ''}">
                    <span>個人資料與密碼設定</span>
                </a>
                <button type="button" class="ed-nav-action-btn" id="ed-nav-logout-btn">登出系統</button>
              `
            : `
                <a href="login.html" class="ed-nav-action-btn">登入 / 申請註冊帳號</a>
              `;

        const wrapper = document.createElement('nav');
        wrapper.id = 'ed-nav-wrapper';
        wrapper.className = 'ed-nav-wrapper';
        wrapper.setAttribute('aria-label', '全站功能導覽');
        wrapper.innerHTML = `
            <button type="button" class="ed-hamburger-btn" id="ed-hamburger-btn" title="開啟功能選單">
                <span></span>
                <span></span>
                <span></span>
            </button>
            <div class="ed-nav-drawer">
                <div class="ed-nav-brand">
                    <span class="ed-nav-kicker">NCNU Management College</span>
                    <h2 class="ed-nav-title">管院空間與教學系統</h2>
                </div>
                ${userSection}
                <ul class="ed-nav-list">
                    <li>
                        <a href="index.html" class="ed-nav-link ${currentPage === 'index.html' ? 'active' : ''}">
                            <span>系統首頁</span>
                        </a>
                    </li>
                    <li>
                        <a href="searchings.html" class="ed-nav-link ${currentPage === 'searchings.html' ? 'active' : ''}">
                            <span>空間導覽與教室查詢</span>
                            <span class="ed-nav-lock">免登入</span>
                        </a>
                    </li>
                    <li>
                        <a href="bookings.html" data-require-auth="true" class="ed-nav-link ${currentPage === 'bookings.html' ? 'active' : ''}">
                            <span>空間與物品預約借用</span>
                            ${user ? '' : '<span class="ed-nav-lock">需登入</span>'}
                        </a>
                    </li>
                    <li>
                        <a href="courses.html" data-require-auth="true" class="ed-nav-link ${currentPage === 'courses.html' ? 'active' : ''}">
                            <span>志願排課與個人課表</span>
                            ${user ? '' : '<span class="ed-nav-lock">需登入</span>'}
                        </a>
                    </li>
                    ${adminItem}
                </ul>
                <div class="ed-nav-divider"></div>
                ${authButtons}
            </div>
        `;
        document.body.appendChild(wrapper);

        const btn = document.getElementById('ed-hamburger-btn');
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            wrapper.classList.toggle('open');
        });
        document.addEventListener('click', (e) => {
            if (!wrapper.contains(e.target)) {
                wrapper.classList.remove('open');
            }
        });

        wrapper.querySelectorAll('[data-require-auth="true"]').forEach((link) => {
            link.addEventListener('click', async (e) => {
                if (!getUser()) {
                    e.preventDefault();
                    const go = await showConfirm(
                        '此功能需登入已通過審核的管院帳號方可使用。\n\n是否立即前往登入頁面？',
                        '需要登入帳號'
                    );
                    if (go) {
                        window.location.href = 'login.html';
                    }
                }
            });
        });

        const logoutBtn = document.getElementById('ed-nav-logout-btn');
        if (logoutBtn) {
            logoutBtn.addEventListener('click', async () => {
                const ok = await showConfirm('確定要登出目前帳號嗎？', '登出確認');
                if (ok) logout();
            });
        }
    }

    async function apiFetch(path, options = {}) {
        const user = getUser();
        const headers = Object.assign(
            { 'Content-Type': 'application/json' },
            options.headers || {}
        );
        if (user && user.id) {
            headers['X-User-Id'] = String(user.id);
        }

        const url = path.startsWith('http') ? path : `${API_BASE}${path}`;
        const response = await fetch(url, {
            ...options,
            headers
        });

        let data = {};
        try {
            data = await response.json();
        } catch (e) {
            data = {};
        }

        if (!response.ok) {
            const err = new Error(data.error || `請求失敗 (${response.status})`);
            err.status = response.status;
            err.data = data;
            throw err;
        }
        return data;
    }

    async function requireLogin(redirectTo = 'login.html') {
        const user = getUser();
        if (!user) {
            await showAlert('請先登入帳號後再使用此功能。', '尚未登入');
            window.location.href = redirectTo;
            return null;
        }
        return user;
    }

    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function setupIdleLogout() {
        const IDLE_LIMIT_MS = 30 * 60 * 1000;
        let idleTimer = null;

        function resetTimer() {
            clearTimeout(idleTimer);
            if (!getUser()) return;
            idleTimer = setTimeout(async () => {
                sessionStorage.removeItem('user');
                sessionStorage.removeItem('currentUser');
                localStorage.removeItem('user');
                localStorage.removeItem('currentUser');
                await showAlert('因超過 30 分鐘未操作，系統已自動登出以保護您的帳號安全。', '閒置自動登出');
                window.location.href = 'login.html';
            }, IDLE_LIMIT_MS);
        }

        ['click', 'mousemove', 'keydown', 'scroll', 'touchstart'].forEach((evt) => {
            window.addEventListener(evt, resetTimer, { passive: true });
        });
        resetTimer();
    }

    window.EditorialUI = {
        API_BASE,
        setUser,
        getUser,
        logout,
        alert: showAlert,
        confirm: showConfirm,
        prompt: showPrompt,
        apiFetch,
        requireLogin,
        escapeHtml,
        renderHeaderAuth
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            renderNavigationDrawer();
            renderHeaderAuth();
            setupIdleLogout();
        });
    } else {
        renderNavigationDrawer();
        renderHeaderAuth();
        setupIdleLogout();
    }
})();