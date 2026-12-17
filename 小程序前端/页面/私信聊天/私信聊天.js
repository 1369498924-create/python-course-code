// 【模块职责】职责：一对一聊天：文字/表情/图片/语音/文件/定位/菜品/社区帖子八类消息，外加聊天背景与好友备注。
// 上游：消息中心会话列表、社区作者私信按钮、同学主页私信、消息中心粉丝列表。
// 下游：getChatWith（会话与对方关系/配额）、sendMessage、uploadMessageImage / uploadMessageVoice / uploadMessageFile、transcribeVoice（语音转文字）、followUser、setFriendRemark、getDishThumbs（菜品气泡图）；图片与背景存本地缓存，消息落到私信表。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');
const 菜品缩略图 = require('../../功能实现/菜品缩略图.js');

// 语音：优先使用微信同声传译插件做“录音 + 转文字”；插件未授权时退回普通录音，只发语音不转文字。
// 已接入微信同声传译：录音的同时返回文字；插件未授权时自动退回普通录音，不阻塞聊天。
let 语音插件 = null;
try { 语音插件 = requirePlugin('WechatSI'); } catch (e) { 语音插件 = null; }

// 把后端返回的相对地址（图片/语音/文件/菜品图）拼成完整地址。
function 图片全地址(url) {
  if (!url) return '';
  if (url.indexOf('http') === 0) return url;
  return getApp().globalData.baseUrl.replace(/\/api$/, '') + url;
}

// 统一从后端错误体里取中文提示，取不到就给“发送失败”。
function 错误文案(res) {
  if (!res) return '发送失败';
  return res.detail || res.message || '发送失败';
}

// 文件 / 定位 / 菜品 / 社区帖子消息的 content 是 JSON，前端解析成气泡展示字段
function 解析附件(content, msgType) {
  let data = {};
  try {
    data = JSON.parse(content || '{}');
  } catch (e) {
    return {};
  }
  if (!data || typeof data !== 'object') return {};
  if (msgType === 'file') {
    return {
      fileUrl: data.url || '',
      fileName: data.name || '文件',
      fileSize: Number(data.size) || 0
    };
  }
  if (msgType === 'location') {
    return {
      locationName: data.name || '位置',
      locationAddress: data.address || '',
      latitude: Number(data.latitude) || 0,
      longitude: Number(data.longitude) || 0,
      markers: Number(data.latitude) && Number(data.longitude) ? [{
        id: 1,
        latitude: Number(data.latitude),
        longitude: Number(data.longitude),
        width: 26,
        height: 30,
        callout: {
          content: data.name || '我在这里',
          color: '#1D5838',
          fontSize: 11,
          borderRadius: 8,
          padding: 6,
          bgColor: '#FFFDF7',
          display: 'ALWAYS'
        }
      }] : []
    };
  }
  if (msgType === 'dish') {
    return {
      dishId: data.id || '',
      dishName: data.name || '菜品',
      dishKind: data.kind || '',
      dishCalories: Number(data.calories) || 0,
      dishProtein: Number(data.protein) || 0,
      dishCarbs: Number(data.carbs) || 0,
      dishFat: Number(data.fat) || 0,
      dishFiber: Number(data.fiber) || 0,
      dishSodium: Number(data.sodium) || 0,
      dishImage: data.image || data.imageUrl || data.image_url || '',
      dishPrice: data.price == null ? '' : data.price,
      dishWindow: data.window || data.canteen || ''
    };
  }
  if (msgType === 'post') {
    return {
      postId: Number(data.postId) || 0,
      postTitle: data.title || '社区帖子',
      postAuthor: data.author || '',
      postDishName: data.dishName || '',
      postImage: data.imageUrl || data.image || ''
    };
  }
  return {};
}

const 允许文件后缀 = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'csv', 'zip', 'rar', '7z'];
const 文件大小上限 = 20 * 1024 * 1024;
const 聊天背景存储键 = 'chat_background_map_v1';

Page({
  data: {
    peerId: 0,
    peerName: '',
    peerRealName: '',
    peerRemark: '',
    avatar: '',
    avatarText: '同',
    messages: [],
    input: '',
    scrollTo: '',
    loading: true,
    missingPeer: false,
    canMessage: true,
    canSendMore: true,
    canSendImage: true,
    canSendVoice: true,
    sentCount: 0,
    following: false,
    mutual: false,
    sending: false,
    followLoading: false,
    showPanel: false,
    showRemark: false,
    remarkInput: '',
    voiceMode: false,
    voiceAction: 'text',
    recording: false,
    recognizing: false,
    voiceText: '',
    showBgPanel: false,
    chatBgKey: 'cream',
    chatBgImage: '',
    chatBgStyle: '',
    bgPresets: [
      { key: 'cream', name: '奶油白', tone: 'cream', image: '' },
      { key: 'grid', name: '手账格', tone: 'grid', image: '' },
      { key: 'mint', name: '薄荷绿', tone: 'mint', image: '' },
      { key: 'dusk', name: '暮光', tone: 'dusk', image: '../../素材/主题/暮光.jpg' },
      { key: 'cloud', name: '云海', tone: 'cloud', image: '../../素材/主题/云海.jpg' }
    ],
    emojiList: [
      '😀', '😂', '🥰', '😎', '🤔', '😭', '😡', '👍',
      '👏', '🙏', '🎉', '❤️', '🔥', '🌹', '🍚', '🍜',
      '🥗', '🍎', '☕', '🍗', '🐶', '🐱', '✨', '💪'
    ]
  },

  // 进页面：取对方 id 和昵称，初始化聊天背景和语音，需要发消息才加载；从会话列表带 editRemark=1 进来时记一下，加载完自动弹备注框。
  onLoad(options) {
    const peerId = Number(options.peerId) || 0;
    const peerName = options.name ? decodeURIComponent(options.name) : '私信';
    this.图片本地缓存 = {};
    this.待打开备注 = options.editRemark === '1';
    this.setData({ peerId, peerName, peerRealName: peerName, avatarText: peerName.slice(0, 1), missingPeer: !peerId, loading: !!peerId });
    wx.setNavigationBarTitle({ title: peerName || '私信' });
    this.读取聊天背景();
    this.初始化语音();
    if (peerId) this.load();
  },

  // 每次显示启动 5 秒轮询；如果是从选菜页返回，把全局变量里的待发送菜品真正发出去。
  onShow() {
    if (this.data.missingPeer) return;
    this.startPoll();
    // 从选菜页返回：取回菜品并在聊天页真正发送
    const 待发菜品 = getApp().globalData.待发送菜品;
    if (待发菜品) {
      getApp().globalData.待发送菜品 = null;
      setTimeout(() => this.发送菜品(待发菜品), 120);
    }
  },

  // 页面隐藏时停掉轮询。
  onHide() {
    this.stopPoll();
  },

  // 页面卸载时停轮询、停播放、停录音，避免麦克风和音频一直占用。
  onUnload() {
    this.stopPoll();
    this.停止播放();
    if (this.data.recording) {
      if (this.普通录音) this.普通录音.stop();
      else if (this.data.voiceAction === 'text' && this.语音识别) this.语音识别.stop();
    }
  },

  // 初始化两条录音链路：普通录音（只用 RecorderManager，录音上传后端转写）和同声传译（有插件时用）。重进页面要先解绑旧回调，否则同一条语音会被处理多次；回调必须用 onStart(fn) 形式注册，写成赋值在某些真机上不会触发。
  初始化语音() {
    try {
      this.普通录音 = wx.getRecorderManager();
      // 录音管理器是小程序级单例：重进页面时先解绑旧回调，避免同一条语音被处理多次
      try {
        if (this.普通录音.offStart) this.普通录音.offStart();
        if (this.普通录音.offStop) this.普通录音.offStop();
        if (this.普通录音.offError) this.普通录音.offError();
      } catch (e) {}
      // RecorderManager 的回调必须用 onStart(fn) / onStop(fn) 注册，
      // 不能写 onStop = fn，否则真机上录音结束不会回调，页面会一直卡在“正在识别”。
      this.普通录音.onStart(() => {
        this._录音中 = true;
        // 手指已经松开了才真正启动：直接停掉，避免“按一下就开始录、再也没停”
        if (!this._按压中) {
          this._录音中 = false;
          this.setData({ recording: false, recognizing: false });
          try { this.普通录音.stop(); } catch (e) {}
          return;
        }
        this.setData({ recording: true, recognizing: false });
      });
      this.普通录音.onStop(res => {
        this._录音中 = false;
        this.setData({ recording: false });
        this.处理语音(res && res.tempFilePath, '');
      });
      this.普通录音.onError(err => {
        this._录音中 = false;
        this.setData({ recording: false, recognizing: false });
        wx.showToast({ title: (err && err.errMsg) || '录音失败，请检查麦克风权限', icon: 'none' });
      });
    } catch (e) {
      this.普通录音 = null;
    }

    if (!语音插件) return;
    try {
      this.语音识别 = 语音插件.getRecordRecognitionManager();
      this.语音识别.onStart = () => this.setData({ recording: true, recognizing: false });
      this.语音识别.onRecognize = res => {
        if (res && res.result) this.setData({ voiceText: res.result });
      };
      this.语音识别.onStop = res => {
        this.处理语音(res && res.tempFilePath, (res && res.result) || '');
      };
      this.语音识别.onError = err => {
        this.setData({ recording: false, recognizing: false });
        wx.showToast({ title: (err && err.msg) || '语音识别失败，请重试', icon: 'none' });
      };
    } catch (e) {
      this.语音识别 = null;
    }
  },

  // 每 5 秒拉一次，能收到对方新发的消息
  // 方法：轮询拉新：5 秒一轮拉会话，页面隐藏或卸载立即停表，兼顾实时性与流量。
  startPoll() {
    this.stopPoll();
    this.timer = setInterval(() => this.load(true), 5000);
  },

  // 停掉轮询定时器。
  stopPoll() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  },

  // 加载会话：解析每条消息的附件与各种完整地址；消息没变化时不做整批 setData（地图气泡会跟着重绘来回跳）；顺便刷新对方备注/昵称、是否可发消息、已发条数与各类发送配额。
  // 方法：差异更新：先比对消息条数与最后一条 id，内容没变就不 setData，避免地图/语音气泡反复重绘跳动；附件是 JSON 字符串，逐条解析成展示字段。
  load(silent) {
    if (!this.data.peerId) {
      this.setData({ loading: false, missingPeer: true });
      return Promise.resolve();
    }
    return api.getChatWith(this.data.peerId).then(res => {
      if (res && res.detail) {
        this.setData({ loading: false });
        wx.showToast({ title: res.detail, icon: 'none' });
        return;
      }
      const messages = (res.data || []).map(m => {
        const 附件 = 解析附件(m.content, m.msgType);
        const 图片地址 = m.msgType === 'image' ? 图片全地址(m.imageUrl || m.content) : '';
        return {
          ...m,
          ...附件,
          imageFull: 图片地址,
          imageLocal: 图片地址 ? ((this.图片本地缓存 || {})[图片地址] || '') : '',
          audioFull: m.msgType === 'voice' ? 图片全地址(m.audioUrl || m.content) : '',
          fileUrl: m.msgType === 'file' ? 图片全地址(附件.fileUrl) : '',
          dishImageFull: m.msgType === 'dish' ? 图片全地址(附件.dishImage) : '',
          dishImageThumb: '',
          postImageFull: m.msgType === 'post' ? 图片全地址(附件.postImage) : ''
        };
      });
      const peer = res.peer || {};
      const 真名 = peer.realName || this.data.peerRealName || peer.name || this.data.peerName;
      const 备注 = peer.remark || '';
      const 名字 = peer.name || 备注 || 真名;
      const 头像 = 图片全地址(peer.avatarUrl);
      const 旧消息 = this.data.messages || [];
      const 同一批 = 旧消息.length === messages.length && 旧消息.length > 0
        && String(旧消息[旧消息.length - 1].id) === String(messages[messages.length - 1].id);
      const patch = {
        loading: false,
        canMessage: res.canMessage !== false,
        following: !!res.following,
        mutual: !!res.mutual,
        sentCount: Number(res.sentCount) || 0,
        canSendMore: res.canSendMore !== false,
        canSendImage: res.canSendImage !== false,
        canSendVoice: res.canSendVoice !== false,
        peerRealName: 真名,
        peerRemark: 备注
      };
      // 消息没变化时不要整批 setData：<map> 会重绘，定位气泡就会来回跳
      if (!同一批) {
        patch.messages = messages;
        patch.scrollTo = messages.length ? 'msg-' + messages[messages.length - 1].id : '';
      }
      if (peer.name) {
        patch.peerName = 名字;
        patch.avatarText = 名字.slice(0, 1);
        wx.setNavigationBarTitle({ title: 名字 });
      }
      if (头像 || silent) patch.avatar = 头像;
      this.setData(patch, () => this.补齐聊天气泡菜品图());
      if (this.待打开备注) {
        this.待打开备注 = false;
        if (this.data.canMessage) {
          this.setData({ showRemark: true, remarkInput: this.data.peerRemark || '', showPanel: false, voiceMode: false });
        } else {
          wx.showToast({ title: '先关注对方才能设置备注', icon: 'none' });
        }
      }
    }).catch(() => {
      if (!silent) this.setData({ loading: false });
    });
  },

  // 输入框内容同步。
  输入(e) {
    this.setData({ input: e.detail.value });
  },

  // 发文本：空内容不发，未关注先拦下，发出前先清空输入框（失败会回填）。
  发送() {
    const content = (this.data.input || '').trim();
    if (!content) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    this.setData({ input: '' });
    this.发送内容(content, 'text', content);
  },

  // 统一发送：text 文本 / emoji 表情 / image 图片地址
  发送内容(content, msgType, restore) {
    if (this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      if (restore) this.setData({ input: restore });
      return;
    }
    if (msgType === 'image' && !this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发图片', icon: 'none' });
      return;
    }
    if ((msgType === 'file' || msgType === 'location' || msgType === 'dish') && !this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发文件、定位和菜品', icon: 'none' });
      return;
    }
    if (msgType === 'voice' && !this.data.canSendVoice) {
      wx.showToast({ title: '关注对方后才能发语音', icon: 'none' });
      return;
    }
    this.setData({ sending: true });
    api.sendMessage(this.data.peerId, content, msgType).then(res => {
      if (!res || !res.id) {
        wx.showToast({ title: 错误文案(res), icon: 'none' });
        this.setData({ sending: false });
        if (restore) this.setData({ input: restore });
        this.load(true);
        return;
      }
      const 附件 = 解析附件(res.content, res.msgType);
      haptic.light();
      const item = {
        ...res,
        ...附件,
        imageFull: res.msgType === 'image' ? 图片全地址(res.imageUrl || res.content) : '',
        audioFull: res.msgType === 'voice' ? 图片全地址(res.audioUrl || res.content) : '',
        fileUrl: res.msgType === 'file' ? 图片全地址(附件.fileUrl) : '',
        dishImageFull: res.msgType === 'dish' ? 图片全地址(附件.dishImage) : ''
      };
      const patch = {
        messages: this.data.messages.concat([item]),
        scrollTo: 'msg-' + res.id,
        sending: false,
        sentCount: this.data.sentCount + 1
      };
      this.setData(patch, () => this.补齐聊天气泡菜品图());
    }).catch(err => {
      wx.showToast({ title: 错误文案(err && err.data), icon: 'none' });
      this.setData({ sending: false });
      if (restore) this.setData({ input: restore });
      this.load(true);
    });
  },

  // 表情面板
  切换表情() {
    if (this.data.recording) this.结束录音();
    this.setData({
      showPanel: !this.data.showPanel,
      voiceMode: false
    });
  },

  // 文字 / 语音模式切换：转文字和发语音是两个独立入口，不再混在一起
  切换语音转文字() {
    this.设置语音模式('text');
  },

  // 切到“发语音”模式：录完直接发语音消息，不转文字。
  切换发语音() {
    this.设置语音模式('send');
  },

  // 设置语音模式（text 转文字 / send 发语音）：再点同一模式等于关掉；切过去时顺手确认一次录音权限。
  设置语音模式(action) {
    if (this.data.recording) this.结束录音();
    const 同一个 = this.data.voiceMode && this.data.voiceAction === action;
    this.setData({
      showPanel: false,
      voiceMode: !同一个,
      voiceAction: action,
      voiceText: ''
    });
    if (!同一个 && this._录音权限 !== true) this.确认录音权限(() => {});
  },

  // 语音按钮的默认行为：进入语音转文字模式。
  切换语音() {
    this.设置语音模式('text');
  },

  // 按住说话：先确认录音权限，再决定是同声传译还是普通录音
  开始录音() {
    if (this._录音中 || this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    if (this.data.voiceAction === 'send' && !this.data.canSendVoice) {
      wx.showToast({ title: '关注对方后才能发语音', icon: 'none' });
      return;
    }

    this._按压中 = true;
    this.setData({
      recognizing: false,
      showPanel: false,
      voiceText: ''
    });
    // 已授权过就同步开录，不再等异步 getSetting；否则按住期间等授权回调
    if (this._录音权限 === true) {
      this.启动录音();
      return;
    }
    this.确认录音权限(() => {
      if (!this._按压中) {
        this._录音中 = false;
        this.setData({ recording: false, recognizing: false });
        wx.showToast({ title: '要按住说完再松手', icon: 'none' });
        return;
      }
      this.启动录音();
    });
  },

  // 麦克风权限三段处理：已允许直接放行；曾拒绝就弹窗引导去设置；从没问过就 wx.authorize 申请。
  确认录音权限(通过) {
    wx.getSetting({
      success: res => {
        const 状态 = res && res.authSetting ? res.authSetting['scope.record'] : undefined;
        if (状态 === true) {
          this._录音权限 = true;
          通过();
          return;
        }
        if (状态 === false) {
          this._录音权限 = false;
          wx.showModal({
            title: '需要麦克风权限',
            content: '语音转文字要先用麦克风录音，请在设置里打开麦克风权限。',
            confirmText: '去设置',
            success: r => {
              if (r.confirm) wx.openSetting({});
            }
          });
          return;
        }
        wx.authorize({
          scope: 'scope.record',
          success: () => {
            this._录音权限 = true;
            通过();
          },
          fail: () => {
            this._录音权限 = false;
            wx.showModal({
              title: '需要麦克风权限',
              content: '没有拿到麦克风权限，语音转文字用不了。是否去设置里打开？',
              confirmText: '去设置',
              success: r => {
                if (r.confirm) wx.openSetting({});
              }
            });
          }
        });
      },
      fail: () => 通过()
    });
  },

  // 真正开始录音：手指已经松开就不启动（否则会一直录下去）；用 RecorderManager 录 mp3，再由后端语音接口转写，不依赖同声传译插件是否授权。
  启动录音() {
    // 授权弹窗/异步回调回来时手指可能已经松开，这时不要启动，否则会一直录下去
    if (!this._按压中) {
      this._录音中 = false;
      this.setData({ recording: false, recognizing: false });
      return;
    }
    this._录音中 = true;
    try {
      // 转文字和发语音都走 RecorderManager，再由后端语音接口转写：
      // 不依赖微信同声传译插件是否在小程序后台授权，避免一边能录、一边报错。
      this.普通录音.start({
        format: 'mp3',
        duration: 60000,
        sampleRate: 44100,
        numberOfChannels: 1,
        encodeBitRate: 192000
      });
      // 部分安卓机 onStart 回调慢，这里先给按压反馈；真正失败会由 onError 收回
      this.setData({ recording: true });
    } catch (e) {
      this._录音中 = false;
      this.setData({ recording: false });
      wx.showToast({ title: '录音启动失败，请检查麦克风权限', icon: 'none' });
    }
  },

  // 松手结束录音：切到“识别中”，并起一个 18 秒兜底定时器（部分机型不回调 onStop，不能让页面一直卡住）。
  结束录音() {
    this._按压中 = false;
    if (!this._录音中 && !this.data.recording) return;
    this._录音中 = false;
    this.setData({ recording: false, recognizing: true });
    // 兜底：部分机型录音器没有正常回调 onStop，不能一直卡在“正在识别”
    if (this._识别兜底) clearTimeout(this._识别兜底);
    this._识别兜底 = setTimeout(() => {
      if (!this.data.recognizing) return;
      this.setData({ recognizing: false, recording: false });
      wx.showToast({ title: '没有录到声音，请按住多说一会儿', icon: 'none' });
    }, 18000);
    try {
      if (this.语音识别) this.语音识别.stop();
      else if (this.普通录音) this.普通录音.stop();
    } catch (e) {
      this.setData({ recognizing: false });
    }
  },

  // 录音结束：先上传音频发语音消息，再把识别出的文字填进输入框供用户修改
  // 方法：双模式分流：转文字模式只回填输入框，发语音模式上传音频后直接发语音消息。
  处理语音(tempFilePath, text) {
    if (this._识别兜底) { clearTimeout(this._识别兜底); this._识别兜底 = null; }
    const 识别文字 = (text || '').trim();
    this.setData({ recognizing: false });

    if (!tempFilePath) {
      wx.showToast({ title: '没有录到声音，请重试', icon: 'none' });
      return;
    }

    // 模式一：只转文字，绝不发送语音，识别结果放进输入框供用户修改
    if (this.data.voiceAction === 'text') {
      if (识别文字) {
        this.setData({ voiceText: 识别文字, input: 识别文字 });
        wx.showToast({ title: '已转成文字，可修改后发送', icon: 'none' });
        return;
      }
      this.setData({ recognizing: true });
      let 已收尾 = false;
      const 收尾 = (t) => {
        if (已收尾) return;
        已收尾 = true;
        clearTimeout(timer);
        this.setData({ recognizing: false });
        if (t) {
          this.setData({ voiceText: t, input: ((this.data.input || '') + ' ' + t).trim() });
          wx.showToast({ title: '已转成文字，可修改后发送', icon: 'none' });
        } else {
          wx.showToast({ title: '没听清，再试一次', icon: 'none' });
        }
      };
      const timer = setTimeout(() => 收尾(''), 15000);
      api.transcribeVoice(tempFilePath).then(r => 收尾(((r && r.text) || '').trim())).catch(() => 收尾(''));
      return;
    }

    // 模式二：只发语音，不再自动转文字，也不会把文字塞进输入框
    this._发送语音文件(tempFilePath);
  },

  // 上传音频文件，拿到地址后按语音消息发送。
  _发送语音文件(tempFilePath) {
    api.uploadMessageVoice(tempFilePath).then(up => {
      if (!up || !up.url) {
        wx.showToast({ title: 错误文案(up), icon: 'none' });
        return;
      }
      this.发送内容(up.url, 'voice');
      wx.showToast({ title: '语音已发送', icon: 'none' });
    }).catch(err => {
      wx.showToast({ title: 错误文案(err && err.data), icon: 'none' });
    });
  },

  // 点击语音气泡播放
  播放语音(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) {
      wx.showToast({ title: '语音地址无效', icon: 'none' });
      return;
    }
    this.停止播放();
    const audio = wx.createInnerAudioContext();
    audio.src = url;
    audio.onEnded(() => {
      audio.destroy();
      if (this.当前语音 === audio) this.当前语音 = null;
    });
    audio.onError(() => {
      wx.showToast({ title: '语音播放失败', icon: 'none' });
      audio.destroy();
      if (this.当前语音 === audio) this.当前语音 = null;
    });
    this.当前语音 = audio;
    audio.play();
  },

  // 停止并销毁当前正在播放的语音。
  停止播放() {
    if (this.当前语音) {
      try {
        this.当前语音.stop();
        this.当前语音.destroy();
      } catch (e) {}
      this.当前语音 = null;
    }
  },

  // 点表情直接作为一条表情消息发送，并收起表情面板。
  发表情(e) {
    const emoji = e.currentTarget.dataset.emoji || '';
    if (!emoji) return;
    this.setData({ showPanel: false });
    this.发送内容(emoji, 'emoji');
  },

  // 选图上传后按图片消息发送
  选图片() {
    if (this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    if (!this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发图片', icon: 'none' });
      return;
    }
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sizeType: ['compressed'],
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file || !file.tempFilePath) return;
        this.setData({ sending: true, showPanel: false, voiceMode: false });
        api.uploadMessageImage(file.tempFilePath).then(up => {
          if (!up || !up.url) {
            wx.showToast({ title: 错误文案(up), icon: 'none' });
            this.setData({ sending: false });
            return;
          }
          this.setData({ sending: false });
          this.发送内容(up.url, 'image');
        }).catch(() => this.setData({ sending: false }));
      }
    });
  },

  // 加号：打开更多功能（图片 / 文件 / 定位 / 菜品）
  打开更多() {
    if (this.data.sending) return;
    if (this.data.recording) this.结束录音();
    this.setData({ showPanel: false, voiceMode: false });
    wx.showActionSheet({
      itemList: ['发图片', '发文件', '发定位', '发菜品', '换聊天背景'],
      success: res => {
        if (res.tapIndex === 0) this.选图片();
        else if (res.tapIndex === 1) this.选文件();
        else if (res.tapIndex === 2) this.选位置();
        else if (res.tapIndex === 3) this.选菜品();
        else if (res.tapIndex === 4) this.打开聊天背景();
      }
    });
  },

  // 发文件：从微信聊天文件里选，上传后发送文件消息
  选文件() {
    if (this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    if (!this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发文件', icon: 'none' });
      return;
    }
    wx.chooseMessageFile({
      count: 1,
      type: 'all',
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        const 文件路径 = file && (file.path || file.tempFilePath);
        if (!file || !文件路径) return;
        const 文件名 = file.name || String(文件路径).split('/').pop() || '文件';
        const 后缀 = String(文件名).split('.').pop().toLowerCase();
        if (允许文件后缀.indexOf(后缀) < 0) {
          wx.showToast({ title: '只支持 PDF、Word、Excel、PPT、TXT、CSV、压缩包', icon: 'none' });
          return;
        }
        if (Number(file.size || 0) > 文件大小上限) {
          wx.showToast({ title: '文件不能超过 20MB', icon: 'none' });
          return;
        }
        this.setData({ sending: true });
        wx.showLoading({ title: '上传文件中' });
        api.uploadMessageFile(文件路径, 文件名).then(up => {
          wx.hideLoading();
          this.setData({ sending: false });
          if (!up || !up.url) {
            wx.showToast({ title: 错误文案(up), icon: 'none' });
            return;
          }
          this.发送内容(JSON.stringify({
            url: up.url,
            name: up.name || 文件名,
            size: up.size || file.size || 0
          }), 'file');
        }).catch(err => {
          wx.hideLoading();
          this.setData({ sending: false });
          wx.showToast({ title: 错误文案(err && err.data), icon: 'none' });
        });
      },
      fail: err => {
        if (String((err && err.errMsg) || '').indexOf('cancel') >= 0) return;
        wx.showModal({
          title: '没有选到文件',
          content: '小程序只能从微信聊天文件中选择。先把文件发到“文件传输助手”，再回到这里点发文件。',
          showCancel: false
        });
      }
    });
  },

  // 发定位：先获取当前位置，再把地图中心对准当前位置，选点后发送
  选位置() {
    if (this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    if (!this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发定位', icon: 'none' });
      return;
    }
    wx.getLocation({
      type: 'gcj02',
      success: loc => this.打开地图选点(loc),
      fail: err => {
        const 错误 = String((err && err.errMsg) || '');
        if (错误.indexOf('auth') >= 0 || 错误.indexOf('deny') >= 0) {
          wx.showModal({
            title: '需要位置权限',
            content: '发送定位需要允许小程序获取你的位置，是否去设置里打开？',
            confirmText: '去设置',
            success: res => {
              if (!res.confirm) return;
              wx.openSetting({
                success: setting => {
                  if (setting.authSetting['scope.userLocation']) this.选位置();
                }
              });
            }
          });
          return;
        }
        wx.showToast({ title: '定位失败，请打开手机定位后重试', icon: 'none' });
        // 定位服务不可用时，仍允许用户在地图上手动选一个地点
        this.打开地图选点(null);
      }
    });
  },

  // 打开微信地图选点，选好把地点名、地址、经纬度打包成定位消息发出。
  打开地图选点(当前位置) {
    const 选项 = {
      success: loc => {
        if (!loc || (loc.latitude == null && loc.longitude == null)) {
          wx.showToast({ title: '没有选到位置', icon: 'none' });
          return;
        }
        this.发送内容(JSON.stringify({
          name: loc.name || '位置',
          address: loc.address || '',
          latitude: loc.latitude,
          longitude: loc.longitude
        }), 'location');
      },
      fail: err => {
        if (String((err && err.errMsg) || '').indexOf('cancel') < 0) {
          wx.showToast({ title: '打开地图失败，请检查定位权限', icon: 'none' });
        }
      }
    };
    if (当前位置 && 当前位置.latitude != null && 当前位置.longitude != null) {
      选项.latitude = 当前位置.latitude;
      选项.longitude = 当前位置.longitude;
    }
    wx.chooseLocation(选项);
  },

  // 发菜品：去选菜页挑一道菜，选好后回到聊天页发送菜品卡片
  选菜品() {
    if (this.data.sending) return;
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    if (!this.data.canSendImage) {
      wx.showToast({ title: '互关后才能发菜品', icon: 'none' });
      return;
    }
    // 选菜页通过全局变量把菜品带回来，避免 eventChannel 在返回时偶发不触发
    getApp().globalData.待发送菜品 = null;
    wx.navigateTo({ url: '/页面/选择菜品/选择菜品' });
  },

  // 把菜品打包成菜品消息（名称、大类、六项营养、图片、价格、窗口）发出。
  发送菜品(dish) {
    if (!dish) return;
    this.发送内容(JSON.stringify({
      id: dish.id,
      name: dish.name || '菜品',
      kind: dish.kind || '',
      calories: dish.calories || 0,
      protein: dish.protein || 0,
      carbs: dish.carbs || 0,
      fat: dish.fat || 0,
      fiber: dish.fiber || 0,
      sodium: dish.sodium || 0,
      image: dish.image_url || dish.imageUrl || dish.image || '',
      price: dish.price == null ? '' : dish.price,
      window: dish.canteen || dish.window || ''
    }), 'dish');
  },

  // 点击文件气泡：先下载，再按文件类型预览；不能预览的类型转成“转发文件 / 复制链接”
  打开文件(e) {
    this.下载并处理文件(e, true);
  },

  // 下载按钮：下载后转发到微信聊天，手机端可直接保存/用其他应用打开；失败则可复制链接
  下载文件(e) {
    this.下载并处理文件(e, false);
  },

  // 下载并处理文件的统一逻辑：能预览就 openDocument，不能预览或预览失败就转发文件，下载失败给复制链接的兜底。
  下载并处理文件(e, 尝试预览) {
    const url = e.currentTarget.dataset.url;
    const name = e.currentTarget.dataset.name || '文件';
    if (!url) {
      wx.showToast({ title: '文件地址无效', icon: 'none' });
      return;
    }
    const 后缀 = String(name).split('.').pop().toLowerCase();
    const 可预览 = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx'].indexOf(后缀) >= 0;
    wx.showLoading({ title: 尝试预览 ? '打开文件中' : '下载文件中' });
    wx.downloadFile({
      url,
      success: res => {
        if (res.statusCode !== 200) {
          wx.hideLoading();
          wx.showToast({ title: '文件下载失败，请复制链接到浏览器打开', icon: 'none' });
          return;
        }
        if (尝试预览 && 可预览) {
          wx.openDocument({
            filePath: res.tempFilePath,
            fileType: 后缀,
            showMenu: true,
            success: () => wx.hideLoading(),
            fail: () => {
              // 电脑端/部分手机不支持直接预览时，退回转发文件
              wx.hideLoading();
              this.转发文件到微信(res.tempFilePath, name, url);
            }
          });
          return;
        }
        wx.hideLoading();
        this.转发文件到微信(res.tempFilePath, name, url);
      },
      fail: () => {
        wx.hideLoading();
        wx.showModal({
          title: '文件下载失败',
          content: '接收方可能连不到当前服务器网络。可以复制下载链接，在手机或电脑浏览器里打开下载。',
          confirmText: '复制链接',
          success: r => {
            if (r.confirm) this.复制文件链接(e);
          }
        });
      }
    });
  },

  // 用 shareFileMessage 把文件转发到微信聊天；不支持时退回复制下载链接。
  转发文件到微信(filePath, name, url) {
    if (wx.shareFileMessage) {
      wx.showLoading({ title: '准备转发' });
      wx.shareFileMessage({
        filePath,
        fileName: name,
        success: () => wx.hideLoading(),
        fail: () => {
          wx.hideLoading();
          this.复制文件链接({ currentTarget: { dataset: { url } } });
        }
      });
      return;
    }
    this.复制文件链接({ currentTarget: { dataset: { url } } });
  },

  // 复制文件的下载地址，方便到浏览器里打开。
  复制文件链接(e) {
    const url = e && e.currentTarget && e.currentTarget.dataset ? e.currentTarget.dataset.url : '';
    if (!url) {
      wx.showToast({ title: '文件地址无效', icon: 'none' });
      return;
    }
    wx.setClipboardData({
      data: url,
      success: () => wx.showToast({ title: '下载链接已复制，去浏览器粘贴打开', icon: 'none' })
    });
  },

  // 点击位置气泡：打开微信地图
  打开位置(e) {
    const lat = Number(e.currentTarget.dataset.lat);
    const lng = Number(e.currentTarget.dataset.lng);
    const name = e.currentTarget.dataset.name || '位置';
    const address = e.currentTarget.dataset.address || '';
    if (!lat || !lng) {
      wx.showToast({ title: '位置信息不完整', icon: 'none' });
      return;
    }
    wx.openLocation({ latitude: lat, longitude: lng, name, address, scale: 18 });
  },

  // 点菜品卡片弹出这道菜的热量、蛋白、碳水、脂肪、纤维、钠、窗口和参考价。
  查看菜品(e) {
    const name = e.currentTarget.dataset.name || '菜品';
    const calories = e.currentTarget.dataset.calories || 0;
    const protein = e.currentTarget.dataset.protein || 0;
    const carbs = e.currentTarget.dataset.carbs || 0;
    const fat = e.currentTarget.dataset.fat || 0;
    const fiber = e.currentTarget.dataset.fiber || 0;
    const sodium = e.currentTarget.dataset.sodium || 0;
    const price = e.currentTarget.dataset.price;
    const windowName = e.currentTarget.dataset.window || '';
    wx.showModal({
      title: name,
      content: `热量约 ${calories} 千卡 · 蛋白质 ${protein}g · 碳水 ${carbs}g · 脂肪 ${fat}g${fiber ? ' · 膳食纤维 ' + fiber + 'g' : ''}${sodium ? ' · 钠 ' + sodium + 'mg' : ''}${windowName ? ' · ' + windowName : ''}${price === '' || price == null ? '' : ' · 参考价 ¥' + price}`,
      showCancel: false,
      confirmText: '知道了'
    });
  },

  // 真机加载 http 菜品图可能整块空白：用 /dishes/thumbs 的 base64 小图补一次
  补齐聊天气泡菜品图() {
    const ids = (this.data.messages || [])
      .filter(m => m.msgType === 'dish' && m.dishId)
      .map(m => String(m.dishId))
      .filter((id, index, list) => list.indexOf(id) === index);
    if (!ids.length) return;
    菜品缩略图.取菜品缩略图(ids).then(映射 => {
      let 有变化 = false;
      const messages = (this.data.messages || []).map(m => {
        if (m.msgType !== 'dish' || !m.dishId) return m;
        const thumb = 映射[String(m.dishId)];
        if (thumb && m.dishImageThumb !== thumb) {
          有变化 = true;
          return { ...m, dishImageThumb: thumb };
        }
        return m;
      });
      if (有变化) this.setData({ messages });
    });
  },

  // 菜品图片加载失败时，退回占位图，避免聊天页出现空白
  菜品图片失败(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    const messages = (this.data.messages || []).map(m => {
      if (m.id !== id) return m;
      if (m.dishImageFull) return { ...m, dishImageFull: '' };
      return { ...m, dishImageFull: '', dishImageThumb: '' };
    });
    this.setData({ messages });
  },

  // 从私信里的帖子卡片跳到社区，并把目标帖子 id 放进 globalData（switchTab 不能带参数）。
  打开帖子(e) {
    const postId = Number(e.currentTarget.dataset.postid);
    if (!postId) {
      wx.showToast({ title: '帖子信息不完整', icon: 'none' });
      return;
    }
    getApp().globalData.社区目标帖子 = postId;
    wx.switchTab({ url: '/页面/营养社区/营养社区' });
  },

  // ---------- 聊天背景 ----------
  读取聊天背景() {
    let 背景表 = {};
    try { 背景表 = wx.getStorageSync(聊天背景存储键) || {}; } catch (e) { 背景表 = {}; }
    const 当前 = 背景表[String(this.data.peerId)];
    this.应用聊天背景(当前 || 'preset:cream');
  },

  // 解析背景值（preset:预设 / custom:本地图）并应用到当前会话；自定义图丢了就退回奶油白。
  应用聊天背景(value) {
    let key = 'cream';
    let image = '';
    if (typeof value === 'string' && value.indexOf('preset:') === 0) {
      key = value.slice(7) || 'cream';
    } else if (typeof value === 'string' && value.indexOf('custom:') === 0) {
      key = 'custom';
      image = value.slice(7);
    }
    if (key === 'custom' && !image) key = 'cream';
    const 预设 = (this.data.bgPresets || []).filter(item => item.key === key)[0];
    this.setData({
      chatBgKey: key,
      chatBgImage: image || (预设 ? 预设.image : ''),
      chatBgStyle: ''
    });
  },

  // 打开聊天背景面板（先结束录音、收起表情和语音面板）。
  打开聊天背景() {
    if (this.data.recording) this.结束录音();
    this.setData({ showPanel: false, voiceMode: false, showBgPanel: true });
  },

  // 关闭聊天背景面板。
  关闭聊天背景() {
    this.setData({ showBgPanel: false });
  },

  // 选一套系统预设背景。
  选系统背景(e) {
    const key = e.currentTarget.dataset.key;
    if (!key) return;
    this.设置聊天背景('preset:' + key);
  },

  // 恢复成奶油白。
  恢复默认背景() {
    this.设置聊天背景('preset:cream');
  },

  // 选一张自定义背景图：先复制到本地用户目录再记录（临时路径会被系统清掉），失败就用临时路径；相册隐私协议没配时给明确说明。
  选择自定义背景() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        const temp = file && file.tempFilePath;
        if (!temp) return;
        const 后缀匹配 = String(temp).split('?')[0].match(/\.(jpg|jpeg|png|webp)$/i);
        const 后缀 = 后缀匹配 ? 后缀匹配[0].toLowerCase() : '.jpg';
        const 用户目录 = wx.env && wx.env.USER_DATA_PATH;
        const 持久路径 = 用户目录 ? (用户目录 + '/chat_bg_' + this.data.peerId + '_' + Date.now() + 后缀) : '';
        const 落地 = 路径 => {
          this.设置聊天背景('custom:' + 路径);
        };
        if (!持久路径) { 落地(temp); return; }
        const fs = wx.getFileSystemManager && wx.getFileSystemManager();
        if (!fs) { 落地(temp); return; }
        fs.copyFile({
          srcPath: temp,
          destPath: 持久路径,
          success: () => 落地(持久路径),
          fail: () => 落地(temp)
        });
      },
      fail: err => {
        const msg = (err && err.errMsg) || '';
        if (msg.indexOf('cancel') >= 0) return;
        if (msg.indexOf('privacy') >= 0) {
          wx.showModal({
            title: '暂时不能选择图片',
            content: '小程序还没有完成相册权限的隐私协议配置，请管理员在小程序后台补充后再试。',
            showCancel: false
          });
          return;
        }
        wx.showToast({ title: '没有选中图片', icon: 'none' });
      }
    });
  },

  // 保存背景设置：按对方 id 写进本地缓存表，立刻应用并提示。
  设置聊天背景(value) {
    let 背景表 = {};
    try { 背景表 = wx.getStorageSync(聊天背景存储键) || {}; } catch (e) { 背景表 = {}; }
    背景表[String(this.data.peerId)] = value;
    try { wx.setStorageSync(聊天背景存储键, 背景表); } catch (e) {}
    this.应用聊天背景(value);
    this.setData({ showBgPanel: false });
    wx.showToast({ title: '聊天背景已更换', icon: 'none' });
  },

  // ---------- 图片保存 ----------
  保存聊天图片(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) return;
    wx.showActionSheet({
      itemList: ['保存到手机相册', '查看大图'],
      success: res => {
        if (res.tapIndex === 0) this.保存图片到相册(url);
        else if (res.tapIndex === 1) wx.previewImage({ current: url, urls: [url] });
      }
    });
  },

  // 保存图片：如果是 http 地址先下载再保存；没有相册权限或隐私协议未配置时分别给出对应引导。
  保存图片到相册(url) {
    const 写入相册 = filePath => {
      wx.saveImageToPhotosAlbum({
        filePath,
        success: () => wx.showToast({ title: '已保存到手机相册', icon: 'success' }),
        fail: err => {
          const msg = (err && err.errMsg) || '';
          if (msg.indexOf('privacy') >= 0 || msg.indexOf('scope is not declared') >= 0) {
            wx.showModal({
              title: '暂时不能保存',
              content: '小程序还没有完成相册权限的隐私协议配置，请管理员在小程序后台补充后再试。',
              showCancel: false
            });
            return;
          }
          if (msg.indexOf('auth deny') >= 0 || msg.indexOf('auth denied') >= 0 || msg.indexOf('authorize') >= 0) {
            wx.showModal({
              title: '需要相册权限',
              content: '保存图片需要访问相册，请在设置里打开「保存到相册」权限。',
              confirmText: '去设置',
              success: r => { if (r.confirm) wx.openSetting({}); }
            });
          } else {
            wx.showToast({ title: '保存失败，请重试', icon: 'none' });
          }
        }
      });
    };

    if (/^https?:/i.test(url)) {
      wx.showLoading({ title: '正在保存…' });
      wx.downloadFile({
        url,
        success: res => {
          wx.hideLoading();
          if (res.statusCode >= 200 && res.statusCode < 300 && res.tempFilePath) {
            写入相册(res.tempFilePath);
          } else {
            wx.showToast({ title: '图片下载失败', icon: 'none' });
          }
        },
        fail: () => {
          wx.hideLoading();
          wx.showToast({ title: '图片下载失败，请检查网络', icon: 'none' });
        }
      });
      return;
    }
    写入相册(url);
  },

  // 全屏预览聊天图片。
  预览图片(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) return;
    wx.previewImage({ current: url, urls: [url] });
  },

  // 手机端远程图片加载失败时，用 wx.request 拉取二进制并写到本地临时文件，再用本地路径显示
  图片加载失败(e) {
    const url = e.currentTarget.dataset.url;
    this.缓存聊天图片(url);
  },

  // 把加载失败的远程图片用 request 拉成二进制写到本地临时文件，再换成本地路径显示；同一张图不重复下载。
  // 方法：本地落盘兜底：远程图片加载失败时用 wx.request 拉二进制写进本地临时文件，再换成本地路径显示，同一张图只重试一次。
  缓存聊天图片(url) {
    if (!url || url.indexOf('http') !== 0) return;
    this.图片本地缓存 = this.图片本地缓存 || {};
    this.图片下载中 = this.图片下载中 || {};
    if (this.图片本地缓存[url] || this.图片下载中[url]) return;
    const 用户目录 = wx.env && wx.env.USER_DATA_PATH;
    if (!用户目录) return;
    this.图片下载中[url] = true;

    const 后缀匹配 = String(url).split('?')[0].match(/\.(jpg|jpeg|png|webp|gif)$/i);
    const 后缀 = 后缀匹配 ? 后缀匹配[0].toLowerCase() : '.jpg';
    const 本地路径 = 用户目录 + '/chat_img_' + Date.now() + '_' +
      Math.floor(Math.random() * 10000) + 后缀;

    wx.request({
      url,
      method: 'GET',
      responseType: 'arraybuffer',
      timeout: 30000,
      success: res => {
        if (res.statusCode < 200 || res.statusCode >= 300 || !res.data) {
          delete this.图片下载中[url];
          return;
        }
        const fs = wx.getFileSystemManager && wx.getFileSystemManager();
        if (!fs) {
          delete this.图片下载中[url];
          return;
        }
        fs.writeFile({
          filePath: 本地路径,
          data: res.data,
          success: () => {
            this.图片本地缓存[url] = 本地路径;
            delete this.图片下载中[url];
            const 消息列表 = this.data.messages.map(m => {
              return m.imageFull === url ? { ...m, imageLocal: 本地路径 } : m;
            });
            this.setData({ messages: 消息列表 });
          },
          fail: () => {
            delete this.图片下载中[url];
          }
        });
      },
      fail: () => {
        delete this.图片下载中[url];
      }
    });
  },

  // 给好友设置/修改备注，备注只对自己显示
  编辑备注() {
    if (!this.data.canMessage) {
      wx.showToast({ title: '先关注对方才能设置备注', icon: 'none' });
      return;
    }
    this.setData({
      showRemark: true,
      remarkInput: this.data.peerRemark || '',
      showPanel: false,
      voiceMode: false
    });
  },

  // 关闭备注框并清空输入。
  取消备注() {
    this.setData({ showRemark: false, remarkInput: '' });
  },

  // 备注输入同步。
  输入备注(e) {
    this.setData({ remarkInput: e.detail.value });
  },

  // 保存备注：最多 50 字，留空等于恢复对方真实昵称；保存后标题栏和头像首字一起更新。
  保存备注() {
    const remark = String(this.data.remarkInput || '').trim();
    if (remark.length > 50) {
      wx.showToast({ title: '备注最多 50 个字', icon: 'none' });
      return;
    }
    api.setFriendRemark(this.data.peerId, remark).then(data => {
      const 保存备注 = (data && data.remark) || '';
      const 显示名 = 保存备注 || this.data.peerRealName || this.data.peerName || '同学';
      this.setData({
        peerRemark: 保存备注,
        peerName: 显示名,
        avatarText: 显示名.slice(0, 1),
        showRemark: false,
        remarkInput: ''
      });
      wx.setNavigationBarTitle({ title: 显示名 });
      wx.showToast({ title: 保存备注 ? '备注已保存' : '已恢复原昵称', icon: 'none' });
    }).catch(err => {
      const msg = (err && err.data && err.data.message) || '保存备注失败';
      wx.showToast({ title: msg, icon: 'none' });
    });
  },

  // 未关注时在聊天页直接关注，关注后立刻可以发消息
  关注对方() {
    if (this.data.followLoading) return;
    this.setData({ followLoading: true });
    api.followUser(this.data.peerId).then(res => {
      this.setData({
        following: !!res.following,
        canMessage: !!res.following,
        mutual: !!res.mutual,
        followLoading: false
      });
      wx.showToast({ title: res.following ? '已关注，可以发私信了' : '已取消关注', icon: 'none' });
      this.load(true);
    }).catch(() => {
      this.setData({ followLoading: false });
      wx.showToast({ title: '关注失败，稍后再试', icon: 'none' });
    });
  },

  // 进对方的同学主页。
  查看主页() {
    if (!this.data.peerId) return;
    wx.navigateTo({ url: `/页面/同学主页/同学主页?id=${this.data.peerId}` });
  }
});
