const SecurityModal = {
    overlay: null,
    cmdEl: null,
    motivoEl: null,
    socket: null,
    abierto: false,

    init(socket) {
        this.socket = socket;
        this.overlay = document.getElementById('security-overlay');
        this.cmdEl = document.getElementById('sec-comando');
        this.motivoEl = document.getElementById('sec-motivo');
        document.getElementById('sec-btn-approve')?.addEventListener('click', () => this._responder('si'));
        document.getElementById('sec-btn-cancel')?.addEventListener('click', () => this._responder('no'));
    },

    abrir(data) {
        if (!this.overlay) return;
        this.abierto = true;
        this.cmdEl.textContent = data?.comando || data?.descripcion || 'Operación desconocida';
        this.motivoEl.textContent = data?.motivo || 'Nivel 2/3 — Requiere tu aprobación explícita';
        this.overlay.classList.add('visible');
    },

    cerrar() {
        if (!this.overlay) return;
        this.abierto = false;
        this.overlay.classList.remove('visible');
    },

    _responder(r) {
        this.cerrar();
        this.socket?.emit('security_response', { respuesta: r });
    },
};

const App = {
    socket: null,
    particles: null,
    estadoActual: 'durmiendo',
    vozActiva: true,
    chatAbierto: false,
    pttActivo: false,
    pendientes: [],
    _pendienteTimer: null,

    dom: {},

    init() {
        this.cacheDom();
        this.bindChatEvents();
        this.setupPushToTalk();
        try {
            if (this.dom.canvas && typeof ParticleSystem === 'function') {
                this.particles = new ParticleSystem(this.dom.canvas);
                this.particles.start();
            }
        } catch (err) {
            console.error('[Gaby UI] Error iniciando ParticleSystem:', err);
        }
        this.connectSocket();
    },

    cacheDom() {
        this.dom = {
            canvas: document.getElementById('particle-canvas'),
            statusText: document.getElementById('status-text'),
            chatFab: document.getElementById('chat-fab'),
            chatDrawer: document.getElementById('chat-drawer'),
            chatSubtitle: document.getElementById('chat-subtitle'),
            btnChatClose: document.getElementById('btn-chat-close'),
            btnVozToggle: document.getElementById('btn-voz-toggle'),
            vozToggleLabel: document.getElementById('voz-toggle-label'),
            iconVozOn: document.getElementById('icon-voz-on'),
            iconVozOff: document.getElementById('icon-voz-off'),
            messagesContainer: document.getElementById('messages-container'),
            chatEmpty: document.getElementById('chat-empty'),
            chatActivity: document.getElementById('chat-activity'),
            chatActivityText: document.getElementById('chat-activity-text'),
            inputForm: document.getElementById('input-area'),
            textInput: document.getElementById('text-input'),
        };
    },

    bindChatEvents() {
        this.dom.chatFab?.addEventListener('click', () => this.toggleChat(true));
        this.dom.btnChatClose?.addEventListener('click', () => this.toggleChat(false));
        this.dom.canvas?.addEventListener('click', () => {
            if (this.chatAbierto) this.toggleChat(false);
        });
        this.dom.btnVozToggle?.addEventListener('click', () => this.toggleVoz());

        this.dom.inputForm?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.sendMessage();
        });

        this.dom.textInput?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                this.sendMessage();
            }
        });

        this.dom.textInput?.addEventListener('input', () => {
            const el = this.dom.textInput;
            if (!el) return;
            el.style.height = 'auto';
            el.style.height = `${Math.min(el.scrollHeight, 110)}px`;
        });
    },

    toggleChat(abrir) {
        const nextState = typeof abrir === 'boolean' ? abrir : !this.chatAbierto;
        if (nextState === this.chatAbierto) return;

        if (nextState && this.pttActivo) {
            this.pttActivo = false;
            this.socket?.emit('ptt_estado', { activo: false });
        }

        this.chatAbierto = nextState;
        document.body.classList.toggle('chat-open', nextState);
        this.dom.chatDrawer?.classList.toggle('open', nextState);
        this.dom.chatDrawer?.setAttribute('aria-hidden', String(!nextState));
        this.dom.chatFab?.setAttribute('aria-expanded', String(nextState));

        this.socket?.emit('chat_foco', { activo: nextState });

        if (nextState) {
            requestAnimationFrame(() => this.dom.textInput?.focus());
            this.scrollToBottom();
        } else {
            this.dom.textInput?.blur();
        }

        this.refreshStatusText();
    },

    toggleVoz() {
        const nextVoz = !this.vozActiva;
        this.applyVozEstado(nextVoz);
        this.socket?.emit('toggle_voz', { activo: nextVoz });
    },

    applyVozEstado(activo) {
        this.vozActiva = Boolean(activo);
        const btn = this.dom.btnVozToggle;
        if (btn) {
            btn.classList.toggle('voz-off', !this.vozActiva);
            btn.setAttribute('aria-checked', String(this.vozActiva));
        }
        if (this.dom.vozToggleLabel) {
            this.dom.vozToggleLabel.textContent = this.vozActiva ? 'Voz ON' : 'Solo texto';
        }
        if (this.dom.iconVozOn) {
            this.dom.iconVozOn.style.display = this.vozActiva ? '' : 'none';
        }
        if (this.dom.iconVozOff) {
            this.dom.iconVozOff.style.display = this.vozActiva ? 'none' : '';
        }
        if (this.dom.chatSubtitle) {
            this.dom.chatSubtitle.textContent = this.vozActiva
                ? 'Voz activa · Tecla [M] libre aquí'
                : 'Solo texto · Tecla [M] libre aquí';
        }
        this.refreshStatusText();
    },

    sendMessage() {
        const input = this.dom.textInput;
        if (!input) return;
        const texto = input.value.trim();
        if (!texto) return;

        input.value = '';
        input.style.height = 'auto';

        this.appendMessage('alen', texto);
        if (!this.socket) {
            this.applyProgreso('', 'durmiendo');
            this.appendMessage('system', 'Sin conexión WebSocket con el servidor local de Gaby.');
            input.focus();
            return;
        }

        if (this.socket.connected) {
            this.applyProgreso('Pensando...', 'pensando');
            this.socket.emit('enviar_texto', { texto });
        } else {
            this.pendientes.push(texto);
            this.applyProgreso('Conectando con Gaby...', 'pensando');
            this.programarTimeoutPendientes();
            this.socket.connect();
        }
        input.focus();
    },

    programarTimeoutPendientes() {
        if (this._pendienteTimer) clearTimeout(this._pendienteTimer);
        this._pendienteTimer = setTimeout(() => {
            this._pendienteTimer = null;
            if (!this.socket?.connected && this.pendientes.length > 0) {
                this.pendientes = [];
                this.applyProgreso('', 'durmiendo');
                this.appendMessage(
                    'system',
                    'No se pudo entregar el mensaje: sin respuesta del servidor local de Gaby.',
                );
            }
        }, 6000);
    },

    despacharPendientes() {
        if (this._pendienteTimer) {
            clearTimeout(this._pendienteTimer);
            this._pendienteTimer = null;
        }
        if (!this.socket?.connected || this.pendientes.length === 0) return;
        const cola = this.pendientes.splice(0);
        cola.forEach((texto) => {
            this.applyProgreso('Pensando...', 'pensando');
            this.socket.emit('enviar_texto', { texto });
        });
    },

    esContextoEscritura() {
        if (this.chatAbierto || SecurityModal.abierto) return true;
        const active = document.activeElement;
        if (!active) return false;
        const tag = active.tagName;
        return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || active.isContentEditable;
    },

    setupPushToTalk() {
        window.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && !SecurityModal.abierto && this.chatAbierto) {
                e.preventDefault();
                this.toggleChat(false);
                return;
            }

            if (e.key === 'm' || e.key === 'M') {
                if (e.repeat || e.ctrlKey || e.altKey || e.metaKey) return;
                if (this.esContextoEscritura()) return;

                e.preventDefault();
                if (!this.pttActivo) {
                    this.pttActivo = true;
                    this.applyEstado('escuchando');
                    this.socket?.emit('ptt_estado', { activo: true });
                }
            }
        });

        window.addEventListener('keyup', (e) => {
            if (e.key === 'm' || e.key === 'M') {
                if (!this.pttActivo) return;
                e.preventDefault();
                this.pttActivo = false;
                this.applyEstado('pensando');
                this.socket?.emit('ptt_estado', { activo: false });
            }
        });

        window.addEventListener('blur', () => {
            if (this.pttActivo) {
                this.pttActivo = false;
                this.applyEstado('durmiendo');
                this.socket?.emit('ptt_estado', { activo: false });
            }
        });
    },

    connectSocket() {
        if (typeof io !== 'function') {
            console.error('[Gaby UI] Cliente Socket.IO no disponible.');
            this.appendMessage('system', 'Error cargando el cliente de comunicación local (Socket.IO).');
            return;
        }
        const url = `${location.protocol}//${location.host}`;
        const socket = io(url, {
            transports: ['polling'],
            reconnection: true,
            reconnectionDelay: 500,
            reconnectionDelayMax: 3000,
        });
        this.socket = socket;
        SecurityModal.init(socket);

        socket.on('connect', () => {
            socket.emit('chat_foco', { activo: this.chatAbierto });
            socket.emit('solicitar_estado');
            this.despacharPendientes();
        });

        socket.on('connect_error', (err) => {
            console.warn('[Gaby UI] Error conectando WebSocket:', err?.message || err);
            if (this.pendientes.length === 0) {
                this.applyProgreso('', 'durmiendo');
            }
        });

        socket.on('disconnect', () => {
            if (this.pendientes.length === 0) {
                this.applyEstado('durmiendo');
            }
        });

        socket.on('gaby_estado', ({ estado }) => this.applyEstado(estado));
        socket.on('voz_estado', ({ activo }) => this.applyVozEstado(activo));
        socket.on('gaby_progreso', (data) => {
            if (!data) return;
            this.applyProgreso(data.detalle || '', data.fase || this.estadoActual);
        });
        socket.on('mensaje_nuevo', (data) => {
            if (!data || !data.texto) return;
            this.appendMessage(data.role || 'gaby', data.texto);
        });
        socket.on('historial_ui', ({ mensajes }) => {
            if (!Array.isArray(mensajes)) return;
            this.renderHistorial(mensajes);
        });
        socket.on('gaby_amplitud', (data) => {
            const amp = data?.amplitud ?? data?.val ?? 0;
            this.particles?.setAmplitude(amp);
        });
        socket.on('security_alert', (data) => SecurityModal.abrir(data));
        socket.on('security_alert_cerrar', () => SecurityModal.cerrar());
    },

    applyEstado(estado) {
        const e = estado || 'durmiendo';
        this.estadoActual = e;
        this.particles?.setEstado(e);
        document.body.className = `estado-${e}${this.chatAbierto ? ' chat-open' : ''}`;
        this.refreshStatusText();

        if (e === 'durmiendo') {
            this.applyProgreso('', 'durmiendo');
        } else if (e === 'escuchando') {
            this.applyProgreso('Escuchando...', 'escuchando');
        } else if (e === 'hablando') {
            this.applyProgreso('Respondiendo por voz...', 'hablando');
        } else if (e === 'pensando') {
            if (!this.dom.chatActivity?.classList.contains('visible')) {
                this.applyProgreso('Pensando...', 'pensando');
            }
        }
    },

    applyProgreso(detalle, fase) {
        const bar = this.dom.chatActivity;
        const textEl = this.dom.chatActivityText;
        const f = fase || 'durmiendo';
        const d = (detalle || '').trim();

        const ocupado = Boolean(d) && f !== 'durmiendo';
        this.dom.chatFab?.classList.toggle('has-activity', ocupado);

        if (!bar || !textEl) return;
        if (ocupado) {
            textEl.textContent = d;
            bar.classList.add('visible');
        } else {
            bar.classList.remove('visible');
        }
    },

    refreshStatusText() {
        const el = this.dom.statusText;
        if (!el) return;
        const labels = {
            durmiendo: this.chatAbierto
                ? 'CHAT ABIERTO · [M] ESCRIBE NORMAL'
                : (this.vozActiva ? 'MIC APAGADO · MANTÉN [M]' : 'SOLO TEXTO · MANTÉN [M]'),
            escuchando: 'ESCUCHANDO... SUELTA [M] AL TERMINAR',
            pensando: 'PENSANDO...',
            hablando: 'HABLANDO...',
        };
        el.textContent = labels[this.estadoActual] || 'LISTA';
    },

    renderHistorial(mensajes) {
        const container = this.dom.messagesContainer;
        if (!container) return;

        Array.from(container.querySelectorAll('.msg')).forEach((n) => n.remove());
        if (this.dom.chatEmpty) {
            this.dom.chatEmpty.style.display = mensajes.length === 0 ? '' : 'none';
        }
        mensajes.forEach((m) => {
            if (m && m.texto) {
                this.appendMessage(m.role || 'gaby', m.texto, false);
            }
        });
        this.scrollToBottom();
    },

    appendMessage(role, texto, hacerScroll = true) {
        const container = this.dom.messagesContainer;
        if (!container || !texto) return;

        if (this.dom.chatEmpty) {
            this.dom.chatEmpty.style.display = 'none';
        }

        const r = role === 'alen' || role === 'system' ? role : 'gaby';
        const wrapper = document.createElement('div');
        wrapper.className = `msg ${r}`;

        if (r !== 'system') {
            const label = document.createElement('div');
            label.className = 'msg-label';
            label.textContent = r === 'alen' ? 'Alen' : 'Gaby';
            wrapper.appendChild(label);
        }

        const body = document.createElement('div');
        body.className = 'msg-body';
        this.renderSafeContent(body, String(texto));
        wrapper.appendChild(body);

        container.appendChild(wrapper);
        if (hacerScroll) this.scrollToBottom();
    },

    renderSafeContent(targetEl, rawText) {
        const segments = rawText.split(/(```[\s\S]*?```)/g);
        segments.forEach((seg) => {
            if (!seg) return;
            if (seg.startsWith('```') && seg.endsWith('```') && seg.length >= 6) {
                const pre = document.createElement('pre');
                const inner = seg.slice(3, -3).replace(/^[a-zA-Z0-9_-]+\r?\n/, '');
                pre.textContent = inner.trim();
                targetEl.appendChild(pre);
                return;
            }

            const inlineParts = seg.split(/(`[^`\n]+`)/g);
            inlineParts.forEach((part) => {
                if (!part) return;
                if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
                    const code = document.createElement('code');
                    code.textContent = part.slice(1, -1);
                    targetEl.appendChild(code);
                } else {
                    targetEl.appendChild(document.createTextNode(part));
                }
            });
        });
    },

    scrollToBottom() {
        const container = this.dom.messagesContainer;
        if (!container) return;
        container.scrollTop = container.scrollHeight;
    },
};

document.addEventListener('DOMContentLoaded', () => App.init());
