// 【模块职责】职责：饮食分享社区，含最新/最热/排行榜三个流、发帖、评论（文字/表情/语音/图片）、点赞关注、举报、分享给互关好友与转发微信。
// 上游：底部导航第 3 个 Tab；私信里的帖子卡片、分享卡片带 postId 进来定位。
// 下游：getCommunityPosts / createCommunityPost / deleteCommunityPost / likeCommunityPost / shareCommunityPost、getCommunityComments / addCommunityComment、reportCommunity、getCommunityRank / getCommunityRankHistory、uploadCommunityImage / transcribeVoice、getChatUsers / sendMessage（分享给好友）；写库落到社区帖子、评论、点赞、通知表。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');

// 后端返回的图片是 /static/... 相对地址，这里拼成完整地址给 <image> 用
function 图片全地址(url) {
  if (!url) return '';
  if (/^(http|https|wxfile|file):/i.test(url)) return url;
  const 根地址 = String((getApp().globalData.baseUrl || '')).replace(/\/api\/?$/, '');
  if (!根地址) return url;
  return 根地址 + (url.charAt(0) === '/' ? url : '/' + url);
}

// 给帖子/评论列表批量补上完整图片地址和头像地址。
function 补全图片(list) {
  return list.map(item => ({
    ...item,
    imageFull: 图片全地址(item.imageUrl),
    avatarFull: 图片全地址(item.avatarUrl)
  }));
}

Page({
  data: {
    sort: 'latest',          // latest 最新 / hot 最热 / rank 排行榜
    posts: [],
    page: 1,
    total: 0,
    hasMore: true,
    loading: false,
    rankList: [],
    rankHistory: [],
    rankDate: '',
    rankDateText: '',
    rankTodayDate: '',
    rankTodayText: '',
    rankIsToday: true,
    rankLegacy: false,
    rankMissing: false,
    rankLoading: false,
    selectedRankDate: '',
    highlightId: 0,          // 从好友分享卡片点进来时，高亮那一帖

    // 发布弹层
    showPublish: false,
    publishContent: '',
    publishDish: '',
    publishCalories: '',
    publishImage: '',
    publishMealType: '午餐',
    mealTypes: ['早餐', '午餐', '晚餐', '加餐'],

    // 评论弹层
    showComments: false,
    commentPostId: 0,
    comments: [],
    commentInput: '',
    replyTo: null,
    showCommentEmoji: false,
    commentEmojis: ['😀', '😄', '😁', '😋', '🤤', '😍', '🥰', '😎', '🤗', '😭', '😅', '😂', '🥹', '👍', '👏', '🙏', '💪', '🌿', '🍚', '🍜', '🍎', '🥗', '🍵', '❤️'],
    commentRecording: false,
    commentTranscribing: false,
    commentImageLocal: '',
    commentImageUrl: '',
    commentUploadingImage: false,

    // 分享给互关好友弹层
    showShare: false,
    sharePostId: 0,
    sharePostTitle: '',
    sharePostImage: '',
    shareFriends: [],
    shareLoading: false,
    shareSendingId: 0
  },

  // 统一控制自定义底部导航的显示/隐藏（弹层要盖住导航时先收起）。
  设底栏(hidden) {
    try {
      const bar = this.getTabBar && this.getTabBar();
      if (bar && bar.setData) bar.setData({ hidden: !!hidden });
    } catch (e) {}
  },

  // 离开页面恢复底部导航。
  onHide() {
    this.设底栏(false);
  },

  // 记录从分享卡片带进来的目标帖子 id，初始化评论录音，并打开右上角“发送给朋友 / 分享到朋友圈”菜单。
  onLoad(options) {
    this.__目标帖子 = Number(options && options.postId) || 0;
    this.初始化评论录音();
    // 允许右上角菜单里“发送给朋友 / 分享到朋友圈”
    wx.showShareMenu({
      withShareTicket: true,
      menus: ['shareAppMessage', 'shareTimeline']
    });
  },

  // 从私信里的帖子卡片点过来时（switchTab 不能带参数，用 globalData 传目标帖子）先切回最新流并加载；其余情况按当前 tab 刷新列表或排行榜。
  onShow() {
    // 从私信里的帖子卡片点过来：switchTab 不能带参数，用全局变量传目标帖子
    const 私信目标 = Number((getApp().globalData || {}).社区目标帖子) || 0;
    if (私信目标) {
      getApp().globalData.社区目标帖子 = 0;
      this.__目标帖子 = 私信目标;
      if (this.data.sort === 'rank') {
        this.setData({ sort: 'latest' });
        this.loadPosts(true);
        return;
      }
    }
    if (this.data.sort === 'rank') {
      this.loadRank();
    } else if (!this.data.posts.length) {
      this.loadPosts(true);
    } else {
      this.定位分享帖子();
    }
  },

  // 下拉刷新：排行榜刷榜单，其它刷第一页帖子，最后一定收起刷新动画。
  onPullDownRefresh() {
    const done = () => wx.stopPullDownRefresh();
    if (this.data.sort === 'rank') {
      this.loadRank().then(done).catch(done);
    } else {
      this.loadPosts(true).then(done).catch(done);
    }
  },

  // 触底加载下一页帖子（排行榜和加载中都忽略）。
  onReachBottom() {
    if (this.data.sort === 'rank' || this.data.loading || !this.data.hasMore) return;
    this.loadPosts(false);
  },

  // ---------- 列表 ----------
  changeSort(e) {
    const sort = e.currentTarget.dataset.sort;
    this.setData({ sort });
    if (sort === 'rank') {
      this.loadRank();
    } else {
      this.loadPosts(true);
    }
  },

  // 拉帖子列表（每页 10 条，重置时从第 1 页开始）：补图片地址、算还有没有更多，加载完顺便去定位要跳转的目标帖子。
  // 方法：分页拉取：每页 10 条，重置时从第 1 页开始，补全图片地址后算 hasMore，并顺带定位分享进来的目标帖子。
  loadPosts(reset) {
    const page = reset ? 1 : this.data.page + 1;
    this.setData({ loading: true });

    return api.getCommunityPosts({ page, size: 10, sort: this.data.sort }).then(res => {
      const list = 补全图片(res.data || []);
      const posts = reset ? list : this.data.posts.concat(list);
      const total = res.total || 0;

      this.setData({
        posts,
        page,
        total,
        hasMore: posts.length < total,
        loading: false
      }, () => this.定位分享帖子());
    }).catch(() => {
      this.setData({ loading: false });
      wx.showToast({ title: '加载失败', icon: 'none' });
    });
  },

  // 定位从分享/私信点进来的那条帖子：找到就高亮并滚过去；找不到就继续翻页，翻到底还没有就提示帖子可能已删除。
  定位分享帖子() {
    const id = Number(this.__目标帖子) || 0;
    if (!id) return;
    const post = this.data.posts.find(p => p.id === id);
    if (!post) {
      // 目标帖子可能还在后面几页，继续加载；加载到底还没有就放弃
      if (this.data.hasMore && !this.data.loading) {
        this.loadPosts(false);
      } else {
        this.__目标帖子 = 0;
        wx.showToast({ title: '帖子可能已删除', icon: 'none' });
      }
      return;
    }

    this.__目标帖子 = 0;
    this.setData({ highlightId: id });
    setTimeout(() => {
      wx.pageScrollTo({
        selector: '#post-' + id,
        offsetTop: -20,
        duration: 300
      });
    }, 120);
    setTimeout(() => {
      this.setData({ highlightId: 0 });
    }, 2600);
  },

  // 加载排行榜：并行拉今日榜和前 30 天可查日期，保证日期切换和“今天”标记一致。
  loadRank() {
    this.setData({ rankLoading: true });
    const current = api.getCommunityRank({ limit: 10 });
    const history = api.getCommunityRankHistory(30).catch(() => ({ data: [] }));
    return Promise.all([current, history]).then(([currentRes, historyRes]) => {
      this.applyRank(currentRes);
      this.setData({
        rankHistory: (historyRes && historyRes.data) || [],
        rankTodayDate: (currentRes && currentRes.date) || '',
        rankTodayText: (currentRes && currentRes.dateText) || ''
      });
      this.setData({ rankLoading: false });
    }).catch(() => {
      this.setData({ rankLoading: false });
      wx.showToast({ title: '排行榜加载失败', icon: 'none' });
    });
  },

  // 把榜单结果铺开：列表补图、记日期文案、是否今天、是否老库/缺数据标记。
  // 方法：榜单渲染：补图、标日期文案、标“今天”、标老库/缺数据，保证日期切换和榜单内容一致。
  applyRank(res) {
    const d = res || {};
    this.setData({
      rankList: 补全图片(d.data || []),
      rankDate: d.date || '',
      rankDateText: d.dateText || '',
      rankIsToday: d.isToday !== false,
      rankLegacy: !!d.legacy,
      rankMissing: !!d.missing,
      selectedRankDate: d.date || ''
    });
  },

  // 切到某个历史日期的榜单。
  switchRankDate(e) {
    const date = e.currentTarget.dataset.date;
    if (!date || date === this.data.selectedRankDate || this.data.rankLoading) return;
    this.setData({ rankLoading: true });
    api.getCommunityRank({ date, limit: 10 }).then(res => {
      this.applyRank(res);
      this.setData({ rankLoading: false });
    }).catch(err => {
      this.setData({ rankLoading: false });
      wx.showToast({ title: (err && err.message) || '历史榜单加载失败', icon: 'none' });
    });
  },

  // 手机端 <image> 直接加载局域网 HTTP 图片偶尔会被域名/网络策略拦掉；
  // 失败时用 wx.request 把原图下载到本地临时目录，再换成本地路径显示。
  // 方法：下载重试：http 图片被域名策略拦掉时，用 request 下到本地临时文件再显示，同一张图只重试一次。
  社区图片失败(e) {
    const id = Number(e.currentTarget.dataset.id) || 0;
    const url = String(e.currentTarget.dataset.url || '');
    if (!id || !/^http/i.test(url)) return;

    this.__图片重试 = this.__图片重试 || {};
    if (this.__图片重试[id]) return;
    this.__图片重试[id] = true;

    const 后缀匹配 = url.split('?')[0].match(/\.(jpg|jpeg|png|webp|gif)$/i);
    const 后缀 = 后缀匹配 ? 后缀匹配[1].toLowerCase() : 'jpg';
    const 用户目录 = (wx.env && wx.env.USER_DATA_PATH) || '';
    if (!用户目录) return;
    const 本地路径 = `${用户目录}/community_${id}_${Date.now()}.${后缀}`;

    const 完成 = (path) => {
      const 替换 = (list) => (list || []).map(item => (
        item.id === id ? { ...item, imageFull: path } : item
      ));
      this.setData({
        posts: 替换(this.data.posts),
        rankList: 替换(this.data.rankList)
      });
      this.__图片重试[id] = false;
    };

    wx.request({
      url,
      method: 'GET',
      responseType: 'arraybuffer',
      success: (res) => {
        if (res.statusCode !== 200 || !res.data) {
          this.__图片重试[id] = false;
          return;
        }
        wx.getFileSystemManager().writeFile({
          filePath: 本地路径,
          data: res.data,
          success: () => 完成(本地路径),
          fail: () => {
            this.__图片重试[id] = false;
            wx.showToast({ title: '图片缓存失败', icon: 'none' });
          }
        });
      },
      fail: () => {
        this.__图片重试[id] = false;
        wx.showToast({ title: '图片加载失败，请检查网络', icon: 'none' });
      }
    });
  },

  // 点图片全屏预览。
  预览社区图片(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) return;
    wx.previewImage({ current: url, urls: [url] });
  },

  // ---------- 点赞 / 分享 ----------
  toggleLike(e) {
    const id = Number(e.currentTarget.dataset.id);
    api.likeCommunityPost(id).then(res => {
      const index = this.data.posts.findIndex(p => p.id === id);
      if (index < 0) return;
      const key = 'posts[' + index + ']';
      this.setData({
        [key + '.liked']: res.liked,
        [key + '.likeCount']: res.likeCount
      });
      if (res.liked) wx.vibrateShort({ type: 'light' });
    }).catch(() => wx.showToast({ title: '点赞失败', icon: 'none' }));
  },

  // 关注 / 取关（帖子作者）
  toggleFollow(e) {
    const authorId = Number(e.currentTarget.dataset.id);
    api.followUser(authorId).then(res => {
      const posts = this.data.posts.map(p => (
        p.authorId === authorId ? { ...p, following: res.following } : p
      ));
      this.setData({ posts });
      haptic.light();
      wx.showToast({ title: res.following ? '已关注' : '已取消关注', icon: 'none' });
    }).catch(() => wx.showToast({ title: '操作失败', icon: 'none' }));
  },

  // 打开别人的主页
  goUser(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    wx.navigateTo({ url: `/页面/同学主页/同学主页?id=${id}` });
  },

  // 给帖子作者发私信
  goMessage(e) {
    const { id, name } = e.currentTarget.dataset;
    wx.navigateTo({
      url: `/页面/私信聊天/私信聊天?peerId=${id}&name=${encodeURIComponent(name || '')}`
    });
  },

  // ---------- 分享给互关好友 ----------
  打开分享(e) {
    const id = Number(e.currentTarget.dataset.id);
    const post = this.data.posts.find(p => p.id === id);
    if (!post) {
      wx.showToast({ title: '帖子不存在', icon: 'none' });
      return;
    }
    const title = [post.dishName ? '「' + post.dishName + '」' : '', String(post.content || '').slice(0, 30)]
      .filter(Boolean).join(' · ') || '同学分享的今日饮食';
    const 分享图 = 图片全地址(post.imageUrl || post.imageFull);
    this.__分享帖子 = id;
    this.setData({
      showShare: true,
      showComments: false,
      sharePostId: id,
      sharePostTitle: title,
      sharePostImage: 分享图,
      sharePostLocal: '',
      shareFriends: [],
      shareLoading: true,
      shareSendingId: 0
    });
    this.设底栏(true);
    // 微信转发卡片用本地临时图更稳，先悄悄把原帖图下载到本地
    if (分享图) {
      wx.getImageInfo({
        src: 分享图,
        success: r => { if (this.data.sharePostId === id) this.setData({ sharePostLocal: r.path || '' }); }
      });
    }
    api.getChatUsers('').then(res => {
      const friends = (res.data || [])
        .filter(f => f.mutual)
        .map(f => ({
          ...f,
          avatarText: String(f.name || f.username || '同').slice(0, 1)
        }));
      this.setData({ shareFriends: friends, shareLoading: false });
    }).catch(() => {
      this.setData({ shareFriends: [], shareLoading: false });
      wx.showToast({ title: '好友列表加载失败', icon: 'none' });
    });
  },

  // 关闭分享弹层并恢复底部导航。
  关闭分享() {
    this.setData({ showShare: false, shareSendingId: 0, sharePostImage: '' });
    this.设底栏(false);
  },

  // 把帖子以结构化卡片（帖子 id、标题、作者、菜名、图）发给某个互关好友；只有真正发送成功后才给帖子加一次分享数，不在点按钮时虚增。
  分享给好友(e) {
    if (this.data.shareSendingId) return;
    const friendId = Number(e.currentTarget.dataset.id);
    const friend = this.data.shareFriends.find(f => f.id === friendId);
    const post = this.data.posts.find(p => p.id === this.data.sharePostId);
    if (!friend || !post) {
      wx.showToast({ title: '好友或帖子信息不完整', icon: 'none' });
      return;
    }

    const title = [post.dishName ? '「' + post.dishName + '」' : '', String(post.content || '').slice(0, 40)]
      .filter(Boolean).join(' · ') || '同学分享的今日饮食';
    this.setData({ shareSendingId: friendId });
    api.sendMessage(friendId, JSON.stringify({
      postId: post.id,
      title,
      author: post.author || '',
      dishName: post.dishName || '',
      imageUrl: post.imageUrl || ''
    }), 'post').then(res => {
      if (!res || !res.id) {
        wx.showToast({ title: '发送失败', icon: 'none' });
        this.setData({ shareSendingId: 0 });
        return;
      }
      this.setData({ shareSendingId: 0, showShare: false, sharePostImage: '' });
      this.设底栏(false);
      wx.showToast({ title: '已发给 ' + (friend.name || '好友'), icon: 'success' });
      // 只有真正发送成功后，才记一次分享；不在点击按钮时虚增
      api.shareCommunityPost(post.id).then(sres => {
        const index = this.data.posts.findIndex(p => p.id === post.id);
        if (index >= 0 && sres && sres.shareCount != null) {
          this.setData({ ['posts[' + index + '].shareCount']: sres.shareCount });
        }
      }).catch(() => {});
    }).catch(err => {
      const msg = (err && err.data && (err.data.detail || err.data.message)) || '发送失败';
      wx.showToast({ title: msg, icon: 'none' });
      this.setData({ shareSendingId: 0 });
    });
  },

  // 转发给微信好友：优先用转发按钮上的 data-id，取不到用点按时记下的 id；带 postId 让好友点开能直接定位这条帖子。
  onShareAppMessage(options) {
    // 优先用转发按钮上的 data-id，取不到再用点按时记下的
    const fromButton = options && options.target && options.target.dataset && options.target.dataset.id;
    const postId = Number(fromButton) || this.__分享帖子 || 0;
    this.__分享帖子 = 0;

    if (postId) {
      const post = this.data.posts.find(p => p.id === postId);

      const 菜名 = post && post.dishName ? '「' + post.dishName + '」' : '今天的食堂';
      const 正文 = post && post.content ? String(post.content).slice(0, 32) : '同学都在吃什么';
      return {
        title: 菜名 + ' · ' + 正文,
        path: '/页面/营养社区/营养社区?postId=' + postId,
        imageUrl: this.data.sharePostLocal || (post && (post.imageUrl || post.imageFull) ? 图片全地址(post.imageUrl || post.imageFull) : '')
      };
    }

    return {
      title: '校园食堂营养助手 · 同学都在吃什么',
      path: '/页面/营养社区/营养社区'
    };
  },

  // 分享到朋友圈：带上帖子 id 和图片。
  onShareTimeline() {
    const postId = Number(this.__分享帖子) || 0;
    this.__分享帖子 = 0;
    const post = postId ? this.data.posts.find(p => p.id === postId) : null;
    return {
      title: post && post.content
        ? String(post.content).slice(0, 40)
        : '校园食堂营养助手 · 同学都在吃什么',
      query: postId ? 'postId=' + postId : '',
      imageUrl: post && post.imageUrl ? 图片全地址(post.imageUrl) : ''
    };
  },

  // 记录一下当前要分享的是哪条，转发回调里用来加分享次数
  markShare(e) {
    this.__分享帖子 = Number(e.currentTarget.dataset.id) || 0;
  },

  // 删除自己的帖子：确认后删除，点赞评论一起清空，然后刷新列表。
  deletePost(e) {
    const id = Number(e.currentTarget.dataset.id);
    wx.showModal({
      title: '删除这条分享？',
      content: '删除后点赞和评论也会一起清空',
      success: res => {
        if (!res.confirm) return;
        api.deleteCommunityPost(id).then(() => {
          wx.showToast({ title: '已删除', icon: 'success' });
          this.loadPosts(true);
        }).catch(() => wx.showToast({ title: '删除失败', icon: 'none' }));
      }
    });
  },

  // ---------- 发布 ----------
  openPublish() {
    this.setData({ showPublish: true });
    this.设底栏(true);
  },

  // 关闭发布弹层。
  closePublish() {
    this.setData({ showPublish: false });
    this.设底栏(false);
  },

  // 空函数，吞掉弹层遮罩上的点击/滚动。
  noop() {},

  // 发布内容输入同步。
  inputContent(e) {
    this.setData({ publishContent: e.detail.value });
  },

  // 发布里的菜名输入同步。
  inputDish(e) {
    this.setData({ publishDish: e.detail.value });
  },

  // 发布里的热量输入同步。
  inputCalories(e) {
    this.setData({ publishCalories: e.detail.value });
  },

  // 选这顿是早餐/午餐/晚餐/加餐。
  chooseMealType(e) {
    this.setData({ publishMealType: e.currentTarget.dataset.type });
  },

  // 发布时选一张图（压缩图）。
  chooseImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: res => {
        this.setData({ publishImage: res.tempFiles[0].tempFilePath });
      }
    });
  },

  // 移除发布图片。
  removeImage() {
    this.setData({ publishImage: '' });
  },

  // 发布帖子：内容必填，有图先上传再发帖；成功后清空表单、切到最新流并刷新列表。
  submitPost() {
    const content = (this.data.publishContent || '').trim();
    if (!content) {
      wx.showToast({ title: '写一句吃了什么吧', icon: 'none' });
      return;
    }

    wx.showLoading({ title: '发布中' });
    const steps = this.data.publishImage
      ? api.uploadCommunityImage(this.data.publishImage).then(r => r.url || '')
      : Promise.resolve('');

    steps.then(imageUrl => api.createCommunityPost({
      content,
      mealType: this.data.publishMealType,
      dishName: (this.data.publishDish || '').trim(),
      calories: Number(this.data.publishCalories) || 0,
      imageUrl
    })).then(() => {
      wx.hideLoading();
      haptic.success();
      wx.showToast({ title: '发布成功', icon: 'success' });
      this.setData({
        showPublish: false,
        publishContent: '',
        publishDish: '',
        publishCalories: '',
        publishImage: '',
        sort: 'latest'
      });
      this.设底栏(false);
      this.loadPosts(true);
    }).catch(err => {
      wx.hideLoading();
      const msg = (err && err.message) ? err.message : '发布失败，检查后端是否启动';
      wx.showToast({ title: msg, icon: 'none' });
    });
  },

  // ---------- 评论 ----------
  openComments(e) {
    const id = Number(e.currentTarget.dataset.id);
    this.setData({
      showComments: true, commentPostId: id, comments: [], commentInput: '',
      replyTo: null, showCommentEmoji: false,
      commentImageLocal: '', commentImageUrl: '', commentUploadingImage: false
    });
    this.设底栏(true);
    api.getCommunityComments(id).then(res => {
      this.setData({ comments: 补全图片(res.data || []) });
    }).catch(() => wx.showToast({ title: '评论加载失败', icon: 'none' }));
  },

  // 关闭评论弹层并恢复底部导航。
  closeComments() {
    this.setData({ showComments: false, replyTo: null, showCommentEmoji: false, commentImageLocal: '', commentImageUrl: '' });
    this.设底栏(false);
  },

  // 评论输入同步。
  inputComment(e) {
    this.setData({ commentInput: e.detail.value });
  },

  // 开关表情面板：键盘和表情面板不能同时占底部，展开表情前先收起键盘。
  切换评论表情() {
    const 展开 = !this.data.showCommentEmoji;
    // 键盘和表情面板不能同时占底部，先收起键盘再展开表情
    if (展开) wx.hideKeyboard();
    this.setData({ showCommentEmoji: 展开 });
  },

  // 点输入框时收起表情面板。
  评论输入聚焦() {
    if (this.data.showCommentEmoji) this.setData({ showCommentEmoji: false });
  },

  // 点表情追加到评论内容后面，并保持表情面板开着方便连续选。
  选择评论表情(e) {
    const emoji = e.currentTarget.dataset.emoji || '';
    if (!emoji) return;
    this.setData({ commentInput: (this.data.commentInput || '') + emoji, showCommentEmoji: true });
  },

  // 对某条评论发起回复，记住回复对象 id 和昵称。
  startReply(e) {
    const id = Number(e.currentTarget.dataset.id);
    const name = e.currentTarget.dataset.name || '';
    const target = this.data.comments.find(c => Number(c.id) === id);
    if (!target) return;
    this.setData({ replyTo: { id, name: name || target.author }, commentInput: '' });
  },

  // 取消回复状态。
  cancelReply() {
    this.setData({ replyTo: null });
  },

  // 初始化评论语音输入的录音管理器：录完上传转文字追加到输入框；太短、听不清、超过 15 秒都给出对应提示。
  初始化评论录音() {
    if (this._评论录音) return;
    try {
      const recorder = wx.getRecorderManager();
      this._评论录音 = recorder;
      recorder.onStart(() => this.setData({ commentRecording: true }));
      recorder.onStop(res => {
        this.setData({ commentRecording: false });
        if (Number(res.duration) < 500) {
          wx.showToast({ title: '说话时间太短了', icon: 'none' });
          return;
        }
        this.setData({ commentTranscribing: true });
        let 已收尾 = false;
        const 收尾 = (text, 失败) => {
          if (已收尾) return;
          已收尾 = true;
          clearTimeout(timer);
          this.setData({ commentTranscribing: false });
          if (text) {
            const old = (this.data.commentInput || '').trim();
            this.setData({ commentInput: (old ? old + ' ' : '') + text });
            wx.showToast({ title: '已转成文字，可以修改后再发', icon: 'none' });
          } else {
            wx.showToast({ title: 失败 ? '语音转文字失败，请重试' : '没听清，再说一遍', icon: 'none' });
          }
        };
        const timer = setTimeout(() => 收尾('', true), 15000);
        api.transcribeVoice(res.tempFilePath).then(r => {
          const text = ((r && (r.text || (r.data && r.data.text))) || '').trim();
          收尾(text, !text);
        }).catch(() => 收尾('', true));
      });
      recorder.onError(() => {
        this.setData({ commentRecording: false, commentTranscribing: false });
        wx.showToast({ title: '录音失败，请检查麦克风权限', icon: 'none' });
      });
    } catch (e) {}
  },

  // 点麦克风开始/结束录音：先申请麦克风权限，被拒时弹窗引导去设置里打开。
  切换评论录音() {
    if (this.data.commentTranscribing) return;
    if (this.data.commentRecording) {
      if (this._评论录音) this._评论录音.stop();
      return;
    }
    const 开始 = () => {
      try {
        this._评论录音.start({ format: 'mp3', duration: 60000, sampleRate: 16000, numberOfChannels: 1, encodeBitRate: 48000 });
        wx.showToast({ title: '正在录音，再点一次结束', icon: 'none' });
      } catch (e) {
        wx.showToast({ title: '录音启动失败', icon: 'none' });
      }
    };
    wx.authorize({
      scope: 'scope.record',
      success: 开始,
      fail: () => wx.showModal({
        title: '需要麦克风权限',
        content: '打开麦克风后，才能把你说的话转成评论文字。',
        confirmText: '去设置',
        success: r => {
          if (!r.confirm) return;
          wx.openSetting({
            success: s => {
              if (s.authSetting && s.authSetting['scope.record']) 开始();
            }
          });
        }
      })
    });
  },

  // 给评论配一张图：选完立即上传，上传中禁止重复选择。
  选择评论图片() {
    if (this.data.commentUploadingImage) return;
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file) return;
        this.setData({ commentUploadingImage: true, commentImageLocal: file.tempFilePath });
        api.uploadCommunityImage(file.tempFilePath).then(r => {
          const url = (r && (r.url || (r.data && r.data.url))) || '';
          if (!url) throw new Error('上传失败');
          this.setData({ commentImageUrl: url, commentUploadingImage: false });
        }).catch(() => {
          this.setData({ commentImageLocal: '', commentImageUrl: '', commentUploadingImage: false });
          wx.showToast({ title: '图片上传失败', icon: 'none' });
        });
      }
    });
  },

  // 移除评论图片。
  移除评论图片() {
    this.setData({ commentImageLocal: '', commentImageUrl: '', commentUploadingImage: false });
  },

  // 全屏预览评论图片。
  预览评论图片(e) {
    const src = e.currentTarget.dataset.src;
    if (src) wx.previewImage({ current: src, urls: [src] });
  },

  // 发评论：内容或图片至少有一个，图片还在上传就先拦下；成功后追加到评论列表并把这条帖子的评论数 +1。
  sendComment() {
    const content = (this.data.commentInput || '').trim();
    const imageUrl = this.data.commentImageUrl || '';
    if (!content && !imageUrl) return;
    if (this.data.commentUploadingImage) {
      wx.showToast({ title: '图片还在上传，稍等一下', icon: 'none' });
      return;
    }
    const parentId = this.data.replyTo ? this.data.replyTo.id : null;

    api.addCommunityComment(this.data.commentPostId, content, parentId, imageUrl).then(res => {
      const comments = this.data.comments.concat(补全图片([res]));
      const index = this.data.posts.findIndex(p => p.id === this.data.commentPostId);
      const update = {
        comments,
        commentInput: '',
        replyTo: null,
        commentImageLocal: '',
        commentImageUrl: ''
      };
      if (index >= 0) {
        update['posts[' + index + '].commentCount'] = this.data.posts[index].commentCount + 1;
      }
      this.setData(update);
      haptic.light();
    }).catch(err => wx.showToast({
      title: (err && err.message) || '评论失败',
      icon: 'none',
      duration: 2500
    }));
  },

  // 举报帖子或评论：选举报理由后提交，供后台治理使用。
  reportPost(e) {
    const id = Number(e.currentTarget.dataset.id);
    const type = e.currentTarget.dataset.type || 'post';
    if (!id) return;
    wx.showActionSheet({
      itemList: ['广告或引流', '辱骂/人身攻击', '不实信息', '色情低俗', '其他'],
      success: res => {
        const reasons = ['广告或引流', '辱骂/人身攻击', '不实信息', '色情低俗', '其他'];
        api.reportCommunity({
          targetType: type, targetId: id, reason: reasons[res.tapIndex] || '其他'
        }).then(() => {
          wx.showToast({ title: '已提交举报', icon: 'success' });
        }).catch(err => wx.showToast({ title: (err && err.message) || '举报失败', icon: 'none' }));
      }
    });
  }
});
