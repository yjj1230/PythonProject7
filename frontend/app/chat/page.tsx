'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import {
  Bot,
  FileText,
  FileUp,
  Loader2,
  LogOut,
  Menu,
  MessageSquare,
  Plus,
  Send,
  Sparkles,
  User,
  X,
} from 'lucide-react';
import {
  chatStream,
  fetchConversationDetail,
  fetchConversations,
  getCookie,
} from '@/lib/api';
import type { Conversation, Message } from '@/types/chat';

const STORAGE_KEY = 'agentteacher:selectedConversationId';

export default function ChatPage() {
  const router = useRouter();
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isHydrating, setIsHydrating] = useState(true);
  const [isConversationLoading, setIsConversationLoading] = useState(false);
  const [conversationId, setConversationId] = useState<number | null>(null);
  const [userId, setUserId] = useState<number | null>(null);
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const [filePreview, setFilePreview] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarError, setSidebarError] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const currentConversation = conversations.find((item) => item.id === conversationId) ?? null;

  useEffect(() => {
    const token = getCookie('token');
    if (!token) {
      router.push('/login');
      return;
    }

    const rawUserId = getCookie('user_id');
    const parsedUserId = rawUserId ? Number(rawUserId) : NaN;
    if (!Number.isFinite(parsedUserId)) {
      router.push('/login');
      return;
    }

    setUserId(parsedUserId);
  }, [router]);

  useEffect(() => {
    if (userId == null) return;
    void hydrateConversations();
  }, [userId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    if (conversationId == null) {
      localStorage.removeItem(STORAGE_KEY);
      return;
    }

    localStorage.setItem(STORAGE_KEY, String(conversationId));
  }, [conversationId]);

  const hydrateConversations = async () => {
    setIsHydrating(true);
    setSidebarError('');

    const listResult = await fetchConversations();
    if (!listResult.success) {
      setSidebarError(listResult.error || '加载会话失败');
      setConversations([]);
      setMessages([]);
      setConversationId(null);
      setIsHydrating(false);
      return;
    }

    const conversationList = listResult.conversations || [];
    setConversations(conversationList);

    const storedConversationId = localStorage.getItem(STORAGE_KEY);
    const preferredConversationId = storedConversationId ? Number(storedConversationId) : NaN;
    const targetConversationId = Number.isFinite(preferredConversationId)
      ? preferredConversationId
      : conversationList[0]?.id;

    if (targetConversationId) {
      await loadConversation(targetConversationId);
    } else {
      setMessages([]);
      setConversationId(null);
    }

    setIsHydrating(false);
  };

  const refreshConversationList = async (preferredConversationId?: number | null) => {
    const listResult = await fetchConversations();
    if (!listResult.success) {
      setSidebarError(listResult.error || '加载会话失败');
      return;
    }

    setConversations(listResult.conversations || []);

    if (preferredConversationId) {
      const exists = listResult.conversations?.some((item: Conversation) => item.id === preferredConversationId);
      if (!exists) {
        setConversationId(null);
        setMessages([]);
      }
    }
  };

  const loadConversation = async (targetConversationId: number) => {
    setIsConversationLoading(true);
    const detailResult = await fetchConversationDetail(targetConversationId);

    if (!detailResult.success) {
      setSidebarError(detailResult.error || '加载会话失败');
      setIsConversationLoading(false);
      return;
    }

    setConversationId(targetConversationId);
    setMessages(detailResult.messages || []);
    setSidebarOpen(false);
    setSidebarError('');
    setIsConversationLoading(false);
  };

  const handleLogout = () => {
    document.cookie = 'token=; path=/; max-age=0';
    document.cookie = 'user_id=; path=/; max-age=0';
    localStorage.removeItem(STORAGE_KEY);
    router.push('/login');
  };

  const handleFileSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size > 10 * 1024 * 1024) {
      alert('文件大小不能超过 10MB');
      return;
    }

    setUploadedFile(file);

    const reader = new FileReader();
    reader.onload = (event) => {
      setFilePreview(event.target?.result as string);
    };
    reader.readAsDataURL(file);
  };

  const handleRemoveFile = () => {
    setUploadedFile(null);
    setFilePreview(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleSend = async () => {
    if (!input.trim() && !uploadedFile) return;
    if (isLoading || !userId) return;

    const currentInput = input;
    const currentFile = uploadedFile;
    const currentFilePreview = filePreview;

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: currentInput,
      timestamp: new Date().toISOString(),
      file: currentFile
        ? {
            name: currentFile.name,
            type: currentFile.type,
            preview: currentFilePreview || undefined,
          }
        : undefined,
    };

    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsLoading(true);

    const loadingMessage: Message = {
      id: (Date.now() + 1).toString(),
      role: 'assistant',
      content: '',
      timestamp: new Date().toISOString(),
      isLoading: true,
    };
    setMessages((prev) => [...prev, loadingMessage]);

    try {
      let base64Content = null;
      let mimeType = null;

      if (currentFile) {
        const reader = new FileReader();
        base64Content = await new Promise<string>((resolve) => {
          reader.onload = () => {
            const result = reader.result as string;
            resolve(result.split(',')[1]);
          };
          reader.readAsDataURL(currentFile);
        });
        mimeType = currentFile.type;
      }

      const stream = chatStream(currentInput, base64Content, mimeType, conversationId);

      let assistantMessage = '';
      let savedConversationId = conversationId;

      for await (const chunk of stream) {
        if (chunk.type === 'document_analyzed') {
          setMessages((prev) => {
            const updated = [...prev];
            const lastMsg = updated[updated.length - 1];
            if (lastMsg?.isLoading) {
              lastMsg.documentInfo = {
                type: chunk.document_type,
                summary: chunk.summary,
                keyFields: chunk.key_fields,
              };
            }
            return updated;
          });
        } else if (chunk.type === 'chunk') {
          assistantMessage += chunk.content;
          setMessages((prev) => {
            const updated = [...prev];
            const lastMsg = updated[updated.length - 1];
            if (lastMsg) {
              lastMsg.content = assistantMessage;
              lastMsg.isLoading = false;
            }
            return updated;
          });
        } else if (chunk.type === 'done') {
          savedConversationId = chunk.conversation_id;
          setConversationId(savedConversationId);
        } else if (chunk.type === 'error') {
          setMessages((prev) => {
            const updated = [...prev];
            const lastMsg = updated[updated.length - 1];
            if (lastMsg) {
              lastMsg.content = `错误: ${chunk.error}`;
              lastMsg.isLoading = false;
              lastMsg.isError = true;
            }
            return updated;
          });
        }
      }

      handleRemoveFile();

      if (savedConversationId) {
        await refreshConversationList(savedConversationId);
      } else {
        await refreshConversationList();
      }
    } catch (error) {
      setMessages((prev) => {
        const updated = [...prev];
        const lastMsg = updated[updated.length - 1];
        if (lastMsg) {
          lastMsg.content = '网络错误，请稍后重试';
          lastMsg.isLoading = false;
          lastMsg.isError = true;
        }
        return updated;
      });
    } finally {
      setIsLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const handleNewChat = () => {
    setMessages([]);
    setConversationId(null);
    setSidebarOpen(false);
    localStorage.removeItem(STORAGE_KEY);
    inputRef.current?.focus();
  };

  return (
    <div className="h-screen flex bg-background">
      <div
        className={`
          fixed lg:relative inset-y-0 left-0 z-50 w-72
          transform transition-transform duration-300 ease-in-out
          ${sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'}
          bg-card border-r border-border
        `}
      >
        <div className="flex flex-col h-full">
          <div className="p-4 border-b border-border">
            <Button onClick={handleNewChat} className="w-full justify-start gap-2" variant="outline">
              <Plus className="w-4 h-4" />
              新建对话
            </Button>
          </div>

          <ScrollArea className="flex-1 p-4">
            <div className="space-y-2">
              {sidebarError && (
                <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
                  {sidebarError}
                </div>
              )}

              {isHydrating && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-3 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  正在加载会话...
                </div>
              )}

              {!isHydrating && conversations.length === 0 && (
                <div className="rounded-lg bg-muted/50 p-4 text-sm text-muted-foreground">
                  还没有历史会话，发送第一条消息后会显示在这里。
                </div>
              )}

              {conversations.map((conversation) => (
                <button
                  key={conversation.id}
                  type="button"
                  onClick={() => void loadConversation(conversation.id)}
                  className={`w-full rounded-lg border p-3 text-left transition-colors ${
                    conversation.id === conversationId
                      ? 'border-primary/50 bg-primary/10'
                      : 'border-border bg-muted/30 hover:bg-muted/50'
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{conversation.title}</div>
                      <div className="mt-1 text-xs text-muted-foreground">
                        {conversation.messageCount} 条消息
                      </div>
                      {conversation.lastMessagePreview && (
                        <div className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                          {conversation.lastMessagePreview}
                        </div>
                      )}
                      <div className="mt-1 truncate text-xs text-muted-foreground">
                        {new Date(conversation.updatedAt).toLocaleString()}
                      </div>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </ScrollArea>

          <div className="p-4 border-t border-border">
            <Button
              onClick={handleLogout}
              variant="ghost"
              className="w-full justify-start gap-2 text-muted-foreground hover:text-foreground"
            >
              <LogOut className="w-4 h-4" />
              退出登录
            </Button>
          </div>
        </div>
      </div>

      {sidebarOpen && (
        <div className="fixed inset-0 bg-black/50 z-40 lg:hidden" onClick={() => setSidebarOpen(false)} />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-border flex items-center px-4 gap-4">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setSidebarOpen(!sidebarOpen)}
          >
            <Menu className="w-5 h-5" />
          </Button>

          <div className="flex items-center gap-2 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-primary/10 flex items-center justify-center">
              <Bot className="w-5 h-5 text-primary" />
            </div>
            <div className="min-w-0">
              <div className="font-semibold">AgentTeacher</div>
              {currentConversation && (
                <div className="truncate text-xs text-muted-foreground">
                  {currentConversation.title}
                </div>
              )}
            </div>
          </div>

          <div className="flex-1" />

          {conversationId && (
            <span className="text-sm text-muted-foreground hidden sm:block">
              对话 ID: {conversationId}
            </span>
          )}
        </header>

        <ScrollArea className="flex-1 p-4">
          <div className="max-w-3xl mx-auto space-y-6">
            {(isConversationLoading || isHydrating) && (
              <div className="flex items-center justify-center min-h-[120px] text-muted-foreground">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                正在恢复会话...
              </div>
            )}

            {!isConversationLoading && !isHydrating && messages.length === 0 && (
              <div className="flex flex-col items-center justify-center h-full min-h-[400px] text-center">
                <div className="w-16 h-16 rounded-2xl bg-primary/10 flex items-center justify-center mb-6">
                  <Sparkles className="w-8 h-8 text-primary" />
                </div>
                <h2 className="text-2xl font-bold mb-2">开始对话</h2>
                <p className="text-muted-foreground max-w-md">
                  你的历史会话现在会自动保留。你也可以直接输入问题，或上传文档继续分析。
                </p>
              </div>
            )}

            {!isConversationLoading &&
              !isHydrating &&
              messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex gap-4 ${message.role === 'user' ? 'flex-row-reverse' : ''}`}
                >
                  <Avatar className="w-8 h-8 shrink-0">
                    <AvatarFallback
                      className={
                        message.role === 'user'
                          ? 'bg-primary text-primary-foreground'
                          : 'bg-muted'
                      }
                    >
                      {message.role === 'user' ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
                    </AvatarFallback>
                  </Avatar>

                  <div className={`flex-1 ${message.role === 'user' ? 'text-right' : ''}`}>
                    {message.file && (
                      <div className="inline-block mb-2 p-3 rounded-lg bg-muted/50 text-left">
                        <div className="flex items-center gap-2">
                          <FileText className="w-4 h-4 text-muted-foreground" />
                          <span className="text-sm">{message.file.name}</span>
                        </div>
                      </div>
                    )}

                    {message.documentInfo && (
                      <div className="mb-3 p-4 rounded-lg bg-primary/5 border border-primary/20 text-left">
                        <div className="flex items-center gap-2 mb-2">
                          <FileText className="w-4 h-4 text-primary" />
                          <span className="text-sm font-medium">文档分析结果</span>
                        </div>
                        <p className="text-sm text-muted-foreground mb-2">
                          类型: {message.documentInfo.type}
                        </p>
                        <p className="text-sm">{message.documentInfo.summary}</p>
                      </div>
                    )}

                    <div
                      className={`inline-block px-4 py-3 rounded-2xl text-left ${
                        message.role === 'user'
                          ? 'bg-primary text-primary-foreground'
                          : message.isError
                            ? 'bg-destructive/10 text-destructive'
                            : 'bg-muted'
                      }`}
                    >
                      {message.isLoading ? (
                        <div className="flex items-center gap-2">
                          <Loader2 className="w-4 h-4 animate-spin" />
                          <span className="text-muted-foreground">思考中...</span>
                        </div>
                      ) : (
                        <div className="whitespace-pre-wrap">{message.content}</div>
                      )}
                    </div>

                    <div className="mt-1 text-xs text-muted-foreground">
                      {new Date(message.timestamp).toLocaleTimeString()}
                    </div>
                  </div>
                </div>
              ))}

            <div ref={messagesEndRef} />
          </div>
        </ScrollArea>

        <div className="border-t border-border p-4">
          <div className="max-w-3xl mx-auto">
            {uploadedFile && (
              <div className="mb-3 flex items-center gap-2 p-3 rounded-lg bg-muted/50">
                <FileText className="w-4 h-4 text-muted-foreground" />
                <span className="text-sm flex-1 truncate">{uploadedFile.name}</span>
                <Button variant="ghost" size="icon" className="h-6 w-6" onClick={handleRemoveFile}>
                  <X className="w-4 h-4" />
                </Button>
              </div>
            )}

            <div className="flex gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*,.pdf"
                className="hidden"
                onChange={handleFileSelect}
              />

              <Button
                variant="outline"
                size="icon"
                onClick={() => fileInputRef.current?.click()}
                disabled={isLoading}
              >
                <FileUp className="w-4 h-4" />
              </Button>

              <Input
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="输入消息... (Enter 发送)"
                className="flex-1"
                disabled={isLoading || isConversationLoading || isHydrating}
              />

              <Button
                onClick={() => void handleSend()}
                disabled={isLoading || isConversationLoading || isHydrating || (!input.trim() && !uploadedFile)}
              >
                {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
