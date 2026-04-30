/**
 * 精灵图切割工具 v3 - 流水算法 + 归一化 + 可疑标记
 *
 * 工作流：
 * 1. 打开图片（可选：吸取/设置背景色）
 * 2. 点击"流水切割" → 检测物体 → bbox 合并 → 正方形 → 中位数归一化 → 分块
 * 3. 右侧预览：正常物体蓝框，可疑物体橙色标记
 * 4. 点击"导出 aseprite" → 正常物体 → objects/ ，可疑物体 → suspicious/
 */

// ============ 状态 ============
const state = {
    image: null,
    imageData: '',
    imageName: '',
    imageWidth: 0,
    imageHeight: 0,
    scale: 1,
    offsetX: 0,
    offsetY: 0,
    objects: [],
    tileSize: 16,
    detectMode: 'white',
    bgColor: '#ffffff',      // 背景色（十六进制）
    pickingColor: false,     // 是否处于吸色模式
    medianSize: 0,
};

// ============ DOM 引用 ============
const canvas = document.getElementById('mainCanvas');
const ctx = canvas.getContext('2d');
const fileInput = document.getElementById('fileInput');
const fileInfo = document.getElementById('fileInfo');
const statusLeft = document.getElementById('statusLeft');
const statusRight = document.getElementById('statusRight');
const logPanel = document.getElementById('logPanel');
const objectsSection = document.getElementById('objectsSection');
const objectsList = document.getElementById('objectsList');
const previewModal = document.getElementById('previewModal');
const previewImage = document.getElementById('previewImage');
const previewInfo = document.getElementById('previewInfo');

const statusText = document.getElementById('statusText');
const imageSizeText = document.getElementById('imageSizeText');
const objectCountText = document.getElementById('objectCountText');

const btnDetect = document.getElementById('btnDetect');
const btnExport = document.getElementById('btnExport');
const tileSizeSelect = document.getElementById('tileSize');
const bgColorPicker = document.getElementById('bgColorPicker');
const btnPickColor = document.getElementById('btnPickColor');

// ============ 工具函数 ============
function log(msg, type = 'info') {
    const entry = document.createElement('div');
    entry.className = `log-entry log-${type}`;
    const now = new Date();
    const time = now.toLocaleTimeString('zh-CN', { hour12: false });
    entry.textContent = `[${time}] ${msg}`;
    logPanel.appendChild(entry);
    logPanel.scrollTop = logPanel.scrollHeight;
}

function updateStatus(text) {
    statusLeft.textContent = text;
}

function updateInfo() {
    statusText.textContent = state.image ? '已加载' : '等待操作';
    imageSizeText.textContent = state.image ? `${state.imageWidth} x ${state.imageHeight}` : '-';
    const total = state.objects.length;
    const suspicious = state.objects.filter(o => o.isSuspicious).length;
    objectCountText.textContent = suspicious > 0
        ? `${total} (${suspicious} 可疑)`
        : String(total);
}

// ============ 画布 ============
function resizeCanvas() {
    const container = document.getElementById('canvasContainer');
    canvas.width = container.clientWidth;
    canvas.height = container.clientHeight;
    render();
}

function fitToCanvas() {
    if (!state.image) return;
    const cw = canvas.width;
    const ch = canvas.height;
    if (cw === 0 || ch === 0) return;
    const iw = state.imageWidth;
    const ih = state.imageHeight;
    const scaleX = (cw - 40) / iw;
    const scaleY = (ch - 40) / ih;
    state.scale = Math.min(scaleX, scaleY, 2);
    state.offsetX = (cw - iw * state.scale) / 2;
    state.offsetY = (ch - ih * state.scale) / 2;
}

function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!state.image) return;

    ctx.save();
    ctx.translate(state.offsetX, state.offsetY);
    ctx.scale(state.scale, state.scale);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(state.image, 0, 0);

    for (const obj of state.objects) {
        const { x, y, w, h, cols, rows, isSuspicious, needsForceScale } = obj;

        // 可疑物体橙色，强制缩放红色，正常蓝色
        const color = isSuspicious ? '#FF8800' : (needsForceScale ? '#FF4444' : '#4488FF');

        ctx.strokeStyle = color;
        ctx.lineWidth = 2 / state.scale;
        if (isSuspicious) {
            // 虚线框
            ctx.setLineDash([4 / state.scale, 3 / state.scale]);
        } else {
            ctx.setLineDash([]);
        }
        ctx.strokeRect(x, y, w, h);
        ctx.setLineDash([]);

        // 编号标签
        ctx.fillStyle = color + 'DD';
        ctx.font = `bold ${Math.max(10, 13 / state.scale)}px sans-serif`;
        const label = `#${obj.index + 1}${isSuspicious ? ' !' : ''}`;
        ctx.fillText(label, x + 2, y + 14 / state.scale);

        // 网格信息
        const info = `${cols}x${rows}`;
        ctx.fillStyle = color + 'BB';
        ctx.font = `${Math.max(9, 10 / state.scale)}px sans-serif`;
        const tw = ctx.measureText(info).width;
        ctx.fillText(info, x + w - tw - 3, y + 12 / state.scale);
    }

    ctx.restore();

    // 吸色模式提示
    if (state.pickingColor) {
        ctx.save();
        ctx.fillStyle = 'rgba(255, 200, 0, 0.18)';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#FFCC00';
        ctx.font = 'bold 15px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('点击图片区域吸取背景色', canvas.width / 2, 28);
        ctx.textAlign = 'left';
        ctx.restore();
    }
}

// ============ 窗口事件 ============
window.addEventListener('resize', resizeCanvas);

// ============ 吸色模式 ============
function toggleColorPick() {
    state.pickingColor = !state.pickingColor;
    btnPickColor.classList.toggle('btn-active', state.pickingColor);
    btnPickColor.textContent = state.pickingColor ? '取消' : '吸色';
    canvas.style.cursor = state.pickingColor ? 'crosshair' : '';
    render();
}

canvas.addEventListener('click', (e) => {
    if (!state.pickingColor || !state.image) return;

    // 将画布坐标映射回图像坐标
    const rect = canvas.getBoundingClientRect();
    const cx = (e.clientX - rect.left);
    const cy = (e.clientY - rect.top);
    const imgX = Math.round((cx - state.offsetX) / state.scale);
    const imgY = Math.round((cy - state.offsetY) / state.scale);

    if (imgX < 0 || imgY < 0 || imgX >= state.imageWidth || imgY >= state.imageHeight) {
        return;
    }

    // 用离屏 canvas 采样原始像素
    const offscreen = document.createElement('canvas');
    offscreen.width = state.imageWidth;
    offscreen.height = state.imageHeight;
    const offCtx = offscreen.getContext('2d');
    offCtx.drawImage(state.image, 0, 0);
    const pixel = offCtx.getImageData(imgX, imgY, 1, 1).data;

    const hex = '#' +
        pixel[0].toString(16).padStart(2, '0') +
        pixel[1].toString(16).padStart(2, '0') +
        pixel[2].toString(16).padStart(2, '0');

    state.bgColor = hex;
    bgColorPicker.value = hex;
    log(`吸色成功: ${hex}  RGB(${pixel[0]}, ${pixel[1]}, ${pixel[2]})`, 'ok');

    // 退出吸色模式
    state.pickingColor = false;
    btnPickColor.classList.remove('btn-active');
    btnPickColor.textContent = '吸色';
    canvas.style.cursor = '';
    render();
});

function onBgColorChange() {
    state.bgColor = bgColorPicker.value;
    log(`背景色设为: ${state.bgColor}`, 'info');
    if (state.objects.length > 0) {
        log('背景色已更改，点击"流水切割"重新生成', 'warn');
    }
}

// ============ 打开图片 ============
fileInput.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (ev) => {
        const img = new Image();
        img.onload = () => {
            state.image = img;
            state.imageData = ev.target.result;
            state.imageName = file.name.replace(/\.[^.]+$/, '');
            state.imageWidth = img.width;
            state.imageHeight = img.height;
            state.objects = [];

            btnDetect.disabled = false;
            btnExport.disabled = true;
            objectsSection.style.display = 'none';
            objectsList.innerHTML = '';

            fileInfo.textContent = `${file.name} (${img.width}x${img.height})`;
            document.getElementById('canvasPlaceholder').style.display = 'none';

            fitToCanvas();
            resizeCanvas();
            updateInfo();
            updateStatus(`已加载: ${file.name}`);
            log(`加载图片: ${file.name} (${img.width}x${img.height})`, 'ok');

            uploadImage();
        };
        img.src = ev.target.result;
    };
    reader.readAsDataURL(file);
});

async function uploadImage() {
    try {
        const resp = await fetch('/api/upload', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image: state.imageData, name: state.imageName })
        });
        const data = await resp.json();
        if (!data.success) {
            log('上传失败: ' + (data.error || '未知错误'), 'error');
        } else {
            log('上传成功', 'ok');
        }
    } catch (err) {
        log('上传失败: ' + err.message, 'error');
    }
}

// ============ 流水切割 + 归一化 ============
async function runDetection() {
    if (!state.image) return;

    btnDetect.disabled = true;
    updateStatus('正在检测物体...');
    log('流水算法运行中...', 'info');

    const ts = parseInt(tileSizeSelect.value);
    const mode = state.detectMode;

    try {
        const resp = await fetch('/api/detect', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tileSize: ts,
                mode: mode,
                bgColor: state.bgColor,
            })
        });
        const data = await resp.json();

        if (data.success) {
            state.objects = data.objects;
            state.medianSize = data.medianSize || 0;
            updateInfo();

            const modeLabel = mode === 'black' ? '黑色包边' : '白色背景';
            const suspicious = data.objects.filter(o => o.isSuspicious).length;
            const normal = data.count - suspicious;

            updateStatus(
                `检测完成: ${data.count} 个物体（${modeLabel}）` +
                (suspicious > 0 ? `，${suspicious} 个可疑` : '') +
                `，中位数 ${data.medianSize}px`
            );

            log(`检测到 ${data.count} 个物体（${modeLabel}），中位数尺寸 ${data.medianSize}px`, 'ok');
            if (suspicious > 0) {
                log(`其中 ${suspicious} 个物体尺寸偏差 >30%，已标记（可疑）`, 'warn');
            }
            if (data.forceScaleWarnings && data.forceScaleWarnings.length > 0) {
                log(`物体 #${data.forceScaleWarnings.join(', #')} 执行了强制缩放以适配中位数尺寸`, 'warn');
            }

            btnExport.disabled = false;

            // 废弃块统计
            let totalWaste = 0;
            for (const obj of data.objects) {
                if (obj.wasteCount) totalWaste += obj.wasteCount;
            }
            if (totalWaste > 0) {
                log(`其中 ${totalWaste} 个方块为纯色废弃块`, 'warn');
            }

            showObjectPreviews(data.objects);
            render();
        } else {
            log('检测失败: ' + data.error, 'error');
            updateStatus('检测失败');
        }
    } catch (err) {
        log('网络错误: ' + err.message, 'error');
        updateStatus('检测失败');
    } finally {
        btnDetect.disabled = false;
    }
}

// ============ 物体预览 ============
function showObjectPreviews(objects) {
    objectsSection.style.display = 'block';
    objectsList.innerHTML = '';

    const normal = objects.filter(o => !o.isSuspicious);
    const suspicious = objects.filter(o => o.isSuspicious);

    // 正常物体
    if (normal.length > 0) {
        const groupLabel = document.createElement('div');
        groupLabel.className = 'objects-group-label';
        groupLabel.textContent = `正常物体 (${normal.length})`;
        objectsList.appendChild(groupLabel);
        normal.forEach(obj => objectsList.appendChild(buildObjectCard(obj)));
    }

    // 可疑物体
    if (suspicious.length > 0) {
        const groupLabel = document.createElement('div');
        groupLabel.className = 'objects-group-label objects-group-suspicious';
        groupLabel.textContent = `（可疑）物体 (${suspicious.length}) — 尺寸偏差 >30%`;
        objectsList.appendChild(groupLabel);
        suspicious.forEach(obj => objectsList.appendChild(buildObjectCard(obj)));
    }
}

function buildObjectCard(obj) {
    const card = document.createElement('div');
    card.className = 'object-card' + (obj.isSuspicious ? ' object-card-suspicious' : '');

    const header = document.createElement('div');
    header.className = 'object-card-header';

    const titleSpan = document.createElement('span');
    titleSpan.className = 'object-card-title';
    titleSpan.textContent = `物体 #${obj.index + 1}`;
    if (obj.isSuspicious) {
        const badge = document.createElement('span');
        badge.className = 'badge-suspicious';
        badge.textContent = '可疑';
        titleSpan.appendChild(badge);
    }
    if (obj.needsForceScale) {
        const badge = document.createElement('span');
        badge.className = 'badge-force';
        badge.textContent = '强制缩放';
        titleSpan.appendChild(badge);
    }

    const sizeSpan = document.createElement('span');
    sizeSpan.className = 'object-card-size';
    sizeSpan.textContent = `${obj.w}x${obj.h}px`;

    header.appendChild(titleSpan);
    header.appendChild(sizeSpan);

    const preview = document.createElement('div');
    preview.className = 'object-card-preview';
    const previewImg = document.createElement('img');
    previewImg.src = obj.previewUrl + '?t=' + Date.now();
    previewImg.alt = `物体 ${obj.index + 1}`;
    preview.appendChild(previewImg);

    const footer = document.createElement('div');
    footer.className = 'object-card-footer';

    const ratio = obj.scaleRatio ? ` (×${obj.scaleRatio.toFixed(2)})` : '';
    const targetInfo = obj.targetSize ? `→ ${obj.targetSize}px${ratio}` : '';
    footer.innerHTML = `
        <span>网格 ${obj.cols}x${obj.rows}  ${targetInfo}</span>
        <span>${obj.tileCount} 块${obj.wasteCount > 0 ? ` <span style="color:#ffa726">(${obj.wasteCount}废弃)</span>` : ''}</span>
    `;

    card.appendChild(header);
    card.appendChild(preview);
    card.appendChild(footer);

    card.addEventListener('click', () => {
        previewImage.src = obj.previewUrl + '?t=' + Date.now();
        const suspLabel = obj.isSuspicious ? '【可疑】 ' : '';
        const forceLabel = obj.needsForceScale ? '【强制缩放】 ' : '';
        previewInfo.textContent =
            `${suspLabel}${forceLabel}物体 #${obj.index + 1}  (${obj.x}, ${obj.y}) ${obj.w}x${obj.h}` +
            `  →  目标 ${obj.targetSize}px  ${obj.cols}x${obj.rows} 网格`;
        previewModal.style.display = 'flex';
    });

    return card;
}

// ============ 方块大小变更 ============
function onTileSizeChange() {
    state.tileSize = parseInt(tileSizeSelect.value);
    log(`方块大小切换为: ${state.tileSize}x${state.tileSize}`, 'info');
    if (state.objects.length > 0) {
        log('方块大小已更改，点击"流水切割"重新生成', 'warn');
    }
}

// ============ 检测模式切换 ============
function onModeChange() {
    const modeSelect = document.getElementById('detectMode');
    state.detectMode = modeSelect.value;
    const label = state.detectMode === 'black' ? '黑色包边' : '白色背景';
    log(`检测模式切换为: ${label}`, 'info');

    // 黑色包边模式不需要背景色选择器
    const bgGroup = document.getElementById('bgColorGroup');
    if (bgGroup) {
        bgGroup.style.opacity = state.detectMode === 'black' ? '0.4' : '1';
        bgGroup.style.pointerEvents = state.detectMode === 'black' ? 'none' : '';
    }

    if (state.objects.length > 0) {
        log('检测模式已更改，点击"流水切割"重新生成', 'warn');
    }
}

// ============ 导出 ============
async function exportAll() {
    if (state.objects.length === 0) {
        log('没有可导出的物体', 'warn');
        return;
    }

    btnExport.disabled = true;
    updateStatus('正在导出...');
    log('开始导出 .aseprite 文件...', 'info');

    try {
        const resp = await fetch('/api/export', { method: 'POST' });
        const data = await resp.json();

        if (data.success) {
            updateStatus(`导出完成: ${data.normalCount} 正常 + ${data.suspiciousCount} 可疑`);
            log(`导出完成：${data.normalCount} 个正常物体 → objects/`, 'ok');
            if (data.suspiciousCount > 0) {
                log(`${data.suspiciousCount} 个可疑物体 → suspicious/`, 'warn');
            }
            for (const f of data.files) {
                const suspTag = f.isSuspicious ? '【可疑】' : '';
                const forceTag = f.needsForceScale ? '【强制缩放】' : '';
                const filename = f.aseprite.split('/').pop();
                log(`  ${suspTag}${forceTag} ${filename}  (${f.cols}x${f.rows}, ${f.tileCount} tiles)`,
                    f.isSuspicious ? 'warn' : 'ok');
            }
        } else {
            log('导出失败: ' + data.error, 'error');
            updateStatus('导出失败');
        }
    } catch (err) {
        log('网络错误: ' + err.message, 'error');
        updateStatus('导出失败');
    } finally {
        btnExport.disabled = false;
    }
}

// ============ 预览弹窗 ============
function closePreview() {
    previewModal.style.display = 'none';
}

// ============ 键盘快捷键 ============
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        closePreview();
        if (state.pickingColor) toggleColorPick();
    }
    if ((e.key === 'o' || e.key === 'O') && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        fileInput.click();
    }
});

// ============ 初始化 ============
resizeCanvas();
log('精灵图切割工具 v3 已启动', 'info');
log('工作流: 打开图片 → (可选吸色) → 流水切割 → 导出 aseprite', 'info');
