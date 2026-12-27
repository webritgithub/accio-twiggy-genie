
import { useState, useEffect, useCallback } from 'react'
import {
  Utensils,
  Plus,
  MessageSquare,
  ShoppingBasket,
  Send,
  Settings2,
  LogOut,
  Sparkles,
  Menu,
  X,
  LoaderCircle,
  CheckCircle2,
  AlertCircle,
  MapPin,
  ArrowRight,
  XCircle,
  Trash2,
} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './Dashboard.css'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

const EMPTY_CART = {
  items: [],
  item_count: 0,
  total: 0,
}

function formatPrice(value) {
  return `₹${Number(value || 0).toLocaleString('en-IN')}`
}

// ==========================================
// PREVIEW EXTRACTION
// ==========================================

function extractPreview(toolCalls, toolName, possibleKeys) {
  const previewToolCall = [...(toolCalls || [])]
    .reverse()
    .find(
      (toolCall) =>
        toolCall.tool === toolName &&
        !toolCall.result?.is_error
    )

  if (!previewToolCall) return null

  const content = previewToolCall.result?.content

  if (!Array.isArray(content)) return null

  for (const item of content) {
    let candidate = item

    if (typeof candidate === 'string') {
      try {
        candidate = JSON.parse(candidate)
      } catch {
        continue
      }
    }

    if (!candidate || typeof candidate !== 'object') continue

    const possiblePreviews = [
      candidate,
      ...possibleKeys.map((key) => candidate[key]),
    ]

    const preview = possiblePreviews.find(
      (value) =>
        value &&
        typeof value === 'object' &&
        typeof value.preview_id === 'string'
    )

    if (preview && !preview.error) {
      return preview
    }
  }

  return null
}

function extractOrderPreview(toolCalls) {
  return extractPreview(
    toolCalls,
    'preview_order',
    ['preview', 'order_preview', 'data']
  )
}

function extractCartChangePreview(toolCalls) {
  return extractPreview(
    toolCalls,
    'preview_cart_change',
    ['preview', 'cart_change_preview', 'data']
  )
}

function getPreviewItems(preview) {
  if (Array.isArray(preview?.items)) return preview.items
  if (Array.isArray(preview?.cart?.items)) return preview.cart.items
  if (Array.isArray(preview?.cart_snapshot?.items)) {
    return preview.cart_snapshot.items
  }

  return []
}

function getOrderId(order) {
  return (
    order?.order_id ||
    order?.id ||
    order?.order?.order_id ||
    order?.order?.id ||
    ''
  )
}

// ==========================================
// CART DISPLAY HELPERS
// ==========================================

function getCartPreviewItems(cartData) {
  if (Array.isArray(cartData?.items)) {
    return cartData.items
  }

  if (Array.isArray(cartData?.cart?.items)) {
    return cartData.cart.items
  }

  return []
}

function getCartPreviewTotal(cartData) {
  return (
    cartData?.total ??
    cartData?.total_amount ??
    cartData?.grand_total ??
    0
  )
}

function getCartPreviewCount(cartData) {
  if (typeof cartData?.item_count === 'number') {
    return cartData.item_count
  }

  return getCartPreviewItems(cartData).reduce(
    (total, item) => total + Number(item.quantity || 0),
    0
  )
}

// ==========================================
// RESTORE SAVED MESSAGES
// ==========================================

function restoreMessages(savedMessages) {
  if (!Array.isArray(savedMessages)) return []

  return savedMessages.map((item, index) => {
    const toolCalls = Array.isArray(item.tool_calls)
      ? item.tool_calls
      : []

    const orderPreview =
      item.role === 'assistant'
        ? extractOrderPreview(toolCalls)
        : null

    const cartChangePreview =
      item.role === 'assistant'
        ? extractCartChangePreview(toolCalls)
        : null

    return {
      id: item.message_id || `${item.created_at || 'saved'}-${index}`,
      role: item.role,
      content: item.content || '',
      toolCalls,
      orderPreview,
      orderConfirmed: false,
      orderPlaced: null,
      orderActionError: '',
      cartChangePreview,
      cartChangeStatus: 'pending',
      cartChangeActionError: '',
    }
  })
}

// ==========================================
// CART PREVIEW ITEM LIST
// ==========================================

function CartPreviewItems({ cartData }) {
  const items = getCartPreviewItems(cartData)

  if (items.length === 0) {
    return (
      <p className="cart-preview-empty">
        No items in this cart.
      </p>
    )
  }

  return (
    <div className="cart-preview-items">
      {items.map((item, index) => (
        <div
          className="cart-preview-item"
          key={item.dish_id || item.id || index}
        >
          <div className="cart-preview-item-info">
            <strong>
              {item.name ||
                item.dish_name ||
                item.dish_id ||
                'Food item'}
            </strong>

            {item.dish_id && <span>{item.dish_id}</span>}

            <span>Qty: {item.quantity || 1}</span>
          </div>

          <strong>
            {formatPrice(
              item.subtotal ??
                item.total ??
                Number(item.unit_price || item.price || 0) *
                  Number(item.quantity || 1)
            )}
          </strong>
        </div>
      ))}
    </div>
  )
}

// ==========================================
// CART CHANGE PREVIEW CARD
// ==========================================

function CartChangePreviewCard({
  preview,
  message,
  onConfirm,
  onCancel,
  loading,
}) {
  const currentCart =
    preview.original_cart ||
    preview.current_cart ||
    preview.current ||
    {}

  const proposedCart =
    preview.proposed_cart ||
    preview.updated_cart ||
    preview.proposed ||
    {}

  const status = message.cartChangeStatus || 'pending'

  const isConfirmed = status === 'confirmed'
  const isCancelled = status === 'cancelled'

  const summary =
    preview.summary ||
    preview.message ||
    'Review the proposed changes to your cart.'

  const operation =
    preview.operation ||
    preview.action ||
    ''

  return (
    <div className="cart-change-preview-card">
      <div className="cart-change-preview-heading">
        {isConfirmed ? (
          <CheckCircle2 size={19} />
        ) : isCancelled ? (
          <XCircle size={19} />
        ) : (
          <ShoppingBasket size={19} />
        )}

        <span>
          {isConfirmed
            ? 'Cart updated successfully'
            : isCancelled
              ? 'Cart change cancelled'
              : 'Review cart changes'}
        </span>
      </div>

      <p className="cart-change-summary">
        {isConfirmed
          ? 'Your cart has been updated.'
          : isCancelled
            ? 'Your original cart has been kept unchanged.'
            : summary}
      </p>

      {operation && (
        <p className="cart-change-operation">
          Action: {operation.replaceAll('_', ' ')}
        </p>
      )}

      <div className="cart-change-comparison">
        <div className="cart-change-column">
          <h4>Current cart</h4>

          <CartPreviewItems cartData={currentCart} />

          <div className="cart-change-total">
            <span>Items: {getCartPreviewCount(currentCart)}</span>

            <strong>
              {formatPrice(getCartPreviewTotal(currentCart))}
            </strong>
          </div>
        </div>

        <div className="cart-change-arrow">
          <ArrowRight size={20} />
        </div>

        <div className="cart-change-column proposed">
          <h4>Proposed cart</h4>

          <CartPreviewItems cartData={proposedCart} />

          <div className="cart-change-total">
            <span>Items: {getCartPreviewCount(proposedCart)}</span>

            <strong>
              {formatPrice(getCartPreviewTotal(proposedCart))}
            </strong>
          </div>
        </div>
      </div>

      {preview.budget_warning && !isConfirmed && !isCancelled && (
        <div className="cart-change-error" role="alert">
          <AlertCircle size={16} />
          <span>{preview.budget_warning}</span>
        </div>
      )}

      {preview.expires_at && !isConfirmed && !isCancelled && (
        <p className="cart-change-expiry">
          This preview expires after a limited time.
        </p>
      )}

      {message.cartChangeActionError && (
        <div className="cart-change-error" role="alert">
          <AlertCircle size={16} />
          <span>{message.cartChangeActionError}</span>
        </div>
      )}

      {!isConfirmed && !isCancelled && (
        <>
          <div className="cart-change-actions">
            <button
              type="button"
              className="confirm-cart-change-button"
              onClick={() => onConfirm(preview, message.id)}
              disabled={loading || preview.can_confirm === false}
            >
              {loading ? (
                <LoaderCircle className="spinner" size={17} />
              ) : (
                <CheckCircle2 size={17} />
              )}

              {loading ? 'Processing...' : 'Confirm change'}
            </button>

            <button
              type="button"
              className="cancel-cart-change-button"
              onClick={() => onCancel(preview, message.id)}
              disabled={loading}
            >
              <XCircle size={17} />
              Cancel change
            </button>
          </div>

          <p className="cart-change-note">
            Your actual cart will remain unchanged until you confirm.
          </p>
        </>
      )}
    </div>
  )
}

// ==========================================
// ORDER PREVIEW CARD
// ==========================================

function OrderPreviewCard({
  preview,
  message,
  onConfirm,
  onDismiss,
  loading,
}) {
  const [acknowledgeHighValue, setAcknowledgeHighValue] = useState(false)
  const highValue = Number(preview.total || 0) > 2000
  const items = getPreviewItems(preview)

  const restaurantName =
    preview.restaurant_name ||
    preview.restaurant?.name ||
    'Selected restaurant'

  const deliveryAddress =
    preview.delivery_address ||
    preview.address ||
    ''

  const total =
    preview.total ??
    preview.total_amount ??
    preview.grand_total ??
    preview.subtotal ??
    0

  const orderId = getOrderId(message.orderPlaced)

  return (
    <div className="order-preview-card">
      <div className="order-preview-heading">
        {message.orderPlaced ? (
          <CheckCircle2 size={19} />
        ) : (
          <ShoppingBasket size={19} />
        )}

        <span>
          {message.orderPlaced
            ? 'Order placed successfully'
            : 'Review your order'}
        </span>
      </div>

      {message.orderPlaced ? (
        <div className="order-status-message">
          <strong>Your order has been placed.</strong>

          {orderId && (
            <p className="order-id">Order ID: {orderId}</p>
          )}

          <p>You can ask Twiggy to track your order.</p>
        </div>
      ) : (
        <>
          <div className="order-preview-details">
            <div className="order-preview-row">
              <span>Restaurant</span>
              <strong>{restaurantName}</strong>
            </div>

            {items.length > 0 && (
              <div className="order-preview-items">
                <span className="order-preview-section-label">
                  Items
                </span>

                {items.map((item, index) => (
                  <div
                    className="order-preview-item"
                    key={item.dish_id || item.id || index}
                  >
                    <div>
                      <strong>
                        {item.name ||
                          item.dish_name ||
                          item.dish_id ||
                          'Food item'}
                      </strong>

                      <span>Qty: {item.quantity || 1}</span>
                    </div>

                    <strong>
                      {formatPrice(
                        item.subtotal ??
                          item.total ??
                          Number(item.unit_price || item.price || 0) *
                            Number(item.quantity || 1)
                      )}
                    </strong>
                  </div>
                ))}
              </div>
            )}

            <div className="order-preview-row order-preview-total">
              <span>Total amount</span>
              <strong>{formatPrice(total)}</strong>
            </div>

            {deliveryAddress && (
              <div className="order-preview-address-row">
                <MapPin size={16} />

                <div>
                  <span>Delivery address</span>
                  <strong>{deliveryAddress}</strong>
                </div>
              </div>
            )}
          </div>

          {message.orderActionError && (
            <div className="order-error-message" role="alert">
              <AlertCircle size={16} />
              <span>{message.orderActionError}</span>
            </div>
          )}

          {highValue && (
            <label className="order-preview-note">
              <input type="checkbox" checked={acknowledgeHighValue}
                onChange={(event) => setAcknowledgeHighValue(event.target.checked)} />
              I acknowledge that this order exceeds ₹2,000.
            </label>
          )}
          <div className="order-preview-actions">
            <button
              type="button"
              className="confirm-order-button"
              onClick={() => onConfirm(preview, message.id, acknowledgeHighValue)}
              disabled={loading || (highValue && !acknowledgeHighValue)}
            >
              {loading ? (
                <LoaderCircle className="spinner" size={17} />
              ) : (
                <CheckCircle2 size={17} />
              )}

              {loading
                ? 'Processing...'
                : message.orderConfirmed
                  ? 'Retry placing order'
                  : 'Confirm & place order'}
            </button>

            <button
              type="button"
              className="cancel-preview-button"
              onClick={() => onDismiss(message.id)}
              disabled={loading}
            >
              Dismiss preview
            </button>
          </div>

          <p className="order-preview-note">
            Your order will only be placed after you confirm.
          </p>
        </>
      )}
    </div>
  )
}

// ==========================================
// MAIN DASHBOARD
// ==========================================

function Dashboard({ userId, token, profile, onEditProfile, onLogout }) {
  const [message, setMessage] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)

  const [messages, setMessages] = useState([])
  const [loading, setLoading] = useState(false)
  const [chatError, setChatError] = useState('')

  // Conversation management
  const [conversations, setConversations] = useState([])
  const [conversationId, setConversationId] = useState(null)
  const [conversationLoading, setConversationLoading] = useState(true)
  const [conversationActionLoading, setConversationActionLoading] =
    useState(false)

  // Live cart state
  const [cart, setCart] = useState(EMPTY_CART)
  const [cartLoading, setCartLoading] = useState(true)
  const [cartError, setCartError] = useState('')

  // Checkout action state
  const [orderActionLoadingId, setOrderActionLoadingId] = useState(null)

  // Cart modification action state
  const [cartChangeActionLoadingId, setCartChangeActionLoadingId] =
    useState(null)

  const authHeaders = useCallback(
    () => ({
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    }),
    [token]
  )

  // ==========================================
  // FETCH CURRENT CART
  // ==========================================

  const fetchCart = useCallback(async () => {
    if (!userId) {
      setCart(EMPTY_CART)
      setCartLoading(false)
      return
    }

    try {
      setCartError('')

      const response = await fetch(`${API_BASE_URL}/cart/view`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ user_id: userId }),
      })

      const data = await response.json()

      if (response.status === 404 && data.detail === 'Cart not found. Create a cart first.') {
        setCart(EMPTY_CART)
        return
      }

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Could not load your cart.'
        )
      }

      setCart({
        items: Array.isArray(data.items) ? data.items : [],
        item_count: Number(data.item_count || 0),
        total: Number(data.total || 0),
      })
    } catch (error) {
      console.error('Cart loading error:', error)
      setCartError(error.message || 'Could not load your cart.')
    } finally {
      setCartLoading(false)
    }
  }, [userId, authHeaders])

  useEffect(() => {
    fetchCart()
  }, [fetchCart])

  // ==========================================
  // FETCH CONVERSATION LIST
  // ==========================================

  const fetchConversations = useCallback(async () => {
    const response = await fetch(`${API_BASE_URL}/conversations`, {
      method: 'GET',
      headers: authHeaders(),
    })

    const data = await response.json()

    if (!response.ok) {
      throw new Error(
        typeof data.detail === 'string'
          ? data.detail
          : 'Could not load your conversations.'
      )
    }

    const list = Array.isArray(data.conversations)
      ? data.conversations
      : []

    setConversations(list)

    return list
  }, [authHeaders])

  // ==========================================
  // LOAD A SELECTED CONVERSATION
  // ==========================================

  const loadConversation = useCallback(
    async (selectedConversationId) => {
      if (!selectedConversationId) {
        setConversationId(null)
        setMessages([])
        return
      }

      const response = await fetch(
        `${API_BASE_URL}/conversations/${encodeURIComponent(
          selectedConversationId
        )}/messages`,
        {
          method: 'GET',
          headers: authHeaders(),
        }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Could not load this conversation.'
        )
      }

      setConversationId(selectedConversationId)
      setMessages(restoreMessages(data.messages))
      setMessage('')
      setChatError('')
    },
    [authHeaders]
  )

  // ==========================================
  // INITIAL CONVERSATION RESTORE
  // ==========================================

  useEffect(() => {
    let active = true

    async function initializeConversations() {
      setConversationLoading(true)

      try {
        const list = await fetchConversations()

        if (!active) return

        if (list.length > 0) {
          await loadConversation(list[0].conversation_id)
        } else {
          setConversationId(null)
          setMessages([])
        }
      } catch (error) {
        if (active) {
          console.error('Conversation loading error:', error)
          setChatError(
            error.message || 'Could not restore your conversations.'
          )
        }
      } finally {
        if (active) {
          setConversationLoading(false)
        }
      }
    }

    initializeConversations()

    return () => {
      active = false
    }
  }, [fetchConversations, loadConversation])

  // ==========================================
  // UPDATE CHAT MESSAGE
  // ==========================================

  function updateChatMessage(messageId, updates) {
    setMessages((previous) =>
      previous.map((item) =>
        item.id === messageId
          ? { ...item, ...updates }
          : item
      )
    )
  }

  // ==========================================
  // CREATE A NEW CHAT
  // ==========================================

  async function handleNewChat() {
    if (
      loading ||
      conversationActionLoading ||
      orderActionLoadingId ||
      cartChangeActionLoadingId
    ) {
      return
    }

    setConversationActionLoading(true)
    setChatError('')

    try {
      const response = await fetch(`${API_BASE_URL}/conversations`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ title: 'New chat' }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Could not create a new conversation.'
        )
      }

      const newConversation = data.conversation

      if (!newConversation?.conversation_id) {
        throw new Error('The server did not return a conversation ID.')
      }

      setConversationId(newConversation.conversation_id)
      setMessages([])
      setMessage('')
      setChatError('')
      setSidebarOpen(false)

      await fetchConversations()
    } catch (error) {
      console.error('New conversation error:', error)
      setChatError(error.message || 'Could not create a new chat.')
    } finally {
      setConversationActionLoading(false)
    }
  }

  // ==========================================
  // SWITCH CONVERSATION
  // ==========================================

  async function handleSelectConversation(selectedId) {
    if (
      selectedId === conversationId ||
      loading ||
      conversationActionLoading ||
      orderActionLoadingId ||
      cartChangeActionLoadingId
    ) {
      return
    }

    setConversationActionLoading(true)
    setChatError('')

    try {
      await loadConversation(selectedId)
      setSidebarOpen(false)
    } catch (error) {
      console.error('Conversation switch error:', error)
      setChatError(error.message || 'Could not open this conversation.')
    } finally {
      setConversationActionLoading(false)
    }
  }

  // ==========================================
  // DELETE CONVERSATION
  // ==========================================

  async function handleDeleteConversation(event, selectedId) {
    event.stopPropagation()

    if (
      loading ||
      conversationActionLoading ||
      orderActionLoadingId ||
      cartChangeActionLoadingId
    ) {
      return
    }

    const confirmed = window.confirm(
      'Delete this conversation and all its messages? This cannot be undone.'
    )

    if (!confirmed) return

    setConversationActionLoading(true)
    setChatError('')

    try {
      const response = await fetch(
        `${API_BASE_URL}/conversations/${encodeURIComponent(selectedId)}`,
        {
          method: 'DELETE',
          headers: authHeaders(),
        }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Could not delete this conversation.'
        )
      }

      const remaining = await fetchConversations()

      if (selectedId === conversationId) {
        if (remaining.length > 0) {
          await loadConversation(remaining[0].conversation_id)
        } else {
          setConversationId(null)
          setMessages([])
          setMessage('')
        }
      }
    } catch (error) {
      console.error('Conversation deletion error:', error)
      setChatError(error.message || 'Could not delete this conversation.')
    } finally {
      setConversationActionLoading(false)
    }
  }

  // ==========================================
  // SEND MESSAGE TO TWIGGY
  // ==========================================

  async function handleSendMessage(text = message) {
    const trimmedMessage = text.trim()

    if (
      !trimmedMessage ||
      loading ||
      conversationLoading ||
      conversationActionLoading
    ) {
      return
    }

    if (trimmedMessage.length > 4000) {
      setChatError('Please keep your message under 4,000 characters.')
      return
    }

    const userMessage = {
      id: `${Date.now()}-user`,
      role: 'user',
      content: trimmedMessage,
    }

    setMessages((previous) => [...previous, userMessage])
    setMessage('')
    setChatError('')
    setLoading(true)

    try {
      const response = await fetch(`${API_BASE_URL}/chat`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          message: trimmedMessage,
          conversation_id: conversationId,
        }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Twiggy could not process your message.'
        )
      }

      // The backend creates a conversation automatically
      // if conversation_id was not supplied.
      if (data.conversation_id) {
        setConversationId(data.conversation_id)
      }

      const toolCalls = Array.isArray(data.tool_calls)
        ? data.tool_calls
        : []

      const orderPreview = extractOrderPreview(toolCalls)
      const cartChangePreview = extractCartChangePreview(toolCalls)

      const assistantMessage = {
        id: `${Date.now()}-assistant`,
        role: 'assistant',

        content: cartChangePreview
          ? 'I’ve prepared your cart change. Please review the preview below and confirm or cancel.'
          : (
              data.response ||
              'I could not generate a response. Please try again.'
            ),

        toolCalls,

        orderPreview,
        orderConfirmed: false,
        orderPlaced: null,
        orderActionError: '',

        cartChangePreview,
        cartChangeStatus: 'pending',
        cartChangeActionError: '',
      }

      setMessages((previous) => [
        ...previous,
        assistantMessage,
      ])

      await Promise.all([
        fetchCart(),
        fetchConversations(),
      ])
    } catch (error) {
      console.error('Chat error:', error)

      setChatError(
        error.message === 'Failed to fetch'
          ? 'Cannot connect to Twiggy. Please check that the backend and MCP server are running.'
          : error.message
      )
    } finally {
      setLoading(false)
    }
  }

  // ==========================================
  // CONFIRM CART CHANGE
  // ==========================================

  async function handleConfirmCartChange(preview, messageId) {
    if (!preview?.preview_id) {
      updateChatMessage(messageId, {
        cartChangeActionError:
          'Missing preview ID. Please generate a new cart preview.',
      })

      return
    }

    if (cartChangeActionLoadingId || orderActionLoadingId) return

    const currentMessage = messages.find(
      (item) => item.id === messageId
    )

    if (!currentMessage || currentMessage.cartChangeStatus !== 'pending') {
      return
    }

    setCartChangeActionLoadingId(messageId)

    updateChatMessage(messageId, {
      cartChangeActionError: '',
    })

    try {
      const response = await fetch(
        `${API_BASE_URL}/cart/confirm-change`,
        {
          method: 'POST',
          headers: authHeaders(),
          body: JSON.stringify({
            preview_id: preview.preview_id,
          }),
        }
      )

      const data = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : data.message || 'Could not confirm this cart change.'
        )
      }

      updateChatMessage(messageId, {
        cartChangeStatus: 'confirmed',
        cartChangeActionError: '',
      })

      await fetchCart()
    } catch (error) {
      console.error('Cart confirmation error:', error)

      updateChatMessage(messageId, {
        cartChangeActionError:
          error.message || 'Something went wrong while updating your cart.',
      })
    } finally {
      setCartChangeActionLoadingId(null)
    }
  }

  // ==========================================
  // CANCEL CART CHANGE
  // ==========================================

  async function handleCancelCartChange(preview, messageId) {
    if (!preview?.preview_id) {
      updateChatMessage(messageId, {
        cartChangeActionError:
          'Missing preview ID. Please generate a new cart preview.',
      })

      return
    }

    if (cartChangeActionLoadingId || orderActionLoadingId) return

    const currentMessage = messages.find(
      (item) => item.id === messageId
    )

    if (!currentMessage || currentMessage.cartChangeStatus !== 'pending') {
      return
    }

    setCartChangeActionLoadingId(messageId)

    updateChatMessage(messageId, {
      cartChangeActionError: '',
    })

    try {
      const response = await fetch(
        `${API_BASE_URL}/cart/cancel-change`,
        {
          method: 'POST',
          headers: authHeaders(),
          body: JSON.stringify({
            preview_id: preview.preview_id,
          }),
        }
      )

      const data = await response.json().catch(() => ({}))

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : data.message || 'Could not cancel this cart change.'
        )
      }

      updateChatMessage(messageId, {
        cartChangeStatus: 'cancelled',
        cartChangeActionError: '',
      })

      await fetchCart()
    } catch (error) {
      console.error('Cart cancellation error:', error)

      updateChatMessage(messageId, {
        cartChangeActionError:
          error.message || 'Something went wrong while cancelling the change.',
      })
    } finally {
      setCartChangeActionLoadingId(null)
    }
  }

  // ==========================================
  // CONFIRM AND PLACE ORDER
  // ==========================================

  async function handleConfirmOrder(preview, messageId, acknowledgeHighValue = false) {
    if (!preview?.preview_id) {
      updateChatMessage(messageId, {
        orderActionError:
          'Missing preview ID. Please generate a new checkout preview.',
      })

      return
    }

    if (orderActionLoadingId || cartChangeActionLoadingId) return

    const currentMessage = messages.find(
      (item) => item.id === messageId
    )

    if (!currentMessage || currentMessage.orderPlaced) return

    setOrderActionLoadingId(messageId)

    updateChatMessage(messageId, {
      orderActionError: '',
    })

    try {
      // STEP 1: Confirm the order preview.
      if (!currentMessage.orderConfirmed) {
        const confirmResponse = await fetch(
          `${API_BASE_URL}/orders/confirm`,
          {
            method: 'POST',
            headers: authHeaders(),
            body: JSON.stringify({
              preview_id: preview.preview_id,
              acknowledge_high_value: acknowledgeHighValue,
            }),
          }
        )

        const confirmData = await confirmResponse
          .json()
          .catch(() => ({}))

        if (!confirmResponse.ok) {
          throw new Error(
            typeof confirmData.detail === 'string'
              ? confirmData.detail
              : 'Could not confirm this order preview.'
          )
        }

        updateChatMessage(messageId, {
          orderConfirmed: true,
        })
      }

      // STEP 2: Place order after confirmation succeeds.
      const placeResponse = await fetch(
        `${API_BASE_URL}/orders/place`,
        {
          method: 'POST',
          headers: authHeaders(),
          body: JSON.stringify({
            preview_id: preview.preview_id,
          }),
        }
      )

      const placeData = await placeResponse
        .json()
        .catch(() => ({}))

      if (!placeResponse.ok) {
        throw new Error(
          typeof placeData.detail === 'string'
            ? placeData.detail
            : 'The order was confirmed, but could not be placed. You can retry.'
        )
      }

      updateChatMessage(messageId, {
        orderPlaced: placeData,
        orderActionError: '',
      })

      await fetchCart()
    } catch (error) {
      console.error('Checkout error:', error)

      updateChatMessage(messageId, {
        orderActionError:
          error.message || 'Something went wrong during checkout.',
      })
    } finally {
      setOrderActionLoadingId(null)
    }
  }

  // ==========================================
  // DISMISS ORDER PREVIEW
  // ==========================================

  function handleDismissPreview(messageId) {
    updateChatMessage(messageId, {
      orderPreview: null,
      orderPreviewDismissed: true,
    })
  }

  // ==========================================
  // COMPOSER KEYBOARD
  // ==========================================

  function handleComposerKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      handleSendMessage()
    }
  }

  // ==========================================
  // CONVERSATION TITLE
  // ==========================================

  function getConversationTitle(conversation) {
    const title = conversation.title || 'New chat'
    return title.length > 42
      ? `${title.slice(0, 42)}...`
      : title
  }

  // ==========================================
  // DASHBOARD UI
  // ==========================================

  return (
    <main className="dashboard">

      {/* SIDEBAR */}

      <aside
        className={`dashboard-sidebar ${
          sidebarOpen ? 'sidebar-open' : ''
        }`}
      >
        <div className="sidebar-header">
          <div className="dashboard-brand-icon">
            <Utensils size={22} />
          </div>

          <span>Twiggy Genie</span>

          <button
            type="button"
            className="mobile-close"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X size={20} />
          </button>
        </div>

        <button
          type="button"
          className="new-chat-button"
          onClick={handleNewChat}
          disabled={
            loading ||
            conversationActionLoading ||
            Boolean(orderActionLoadingId) ||
            Boolean(cartChangeActionLoadingId)
          }
        >
          {conversationActionLoading ? (
            <LoaderCircle className="spinner" size={18} />
          ) : (
            <Plus size={18} />
          )}

          New chat
        </button>

        <div className="chat-history">
          <p className="sidebar-section-title">
            YOUR CONVERSATIONS
          </p>

          {conversationLoading ? (
            <div className="empty-history">
              <LoaderCircle className="spinner" size={20} />
              <p>Loading conversations...</p>
            </div>
          ) : conversations.length === 0 ? (
            <div className="empty-history">
              <MessageSquare size={20} />
              <p>No conversations yet</p>
              <span>Your chats will appear here.</span>
            </div>
          ) : (
            <div className="conversation-list">
              {conversations.map((conversation) => {
                const selected =
                  conversation.conversation_id === conversationId

                return (
                  <div
                    className={`conversation-preview ${
                      selected ? 'active-conversation' : ''
                    }`}
                    key={conversation.conversation_id}
                  >
                    <button
                      type="button"
                      className="conversation-select-button"
                      onClick={() =>
                        handleSelectConversation(
                          conversation.conversation_id
                        )
                      }
                      disabled={
                        loading ||
                        conversationActionLoading ||
                        Boolean(orderActionLoadingId) ||
                        Boolean(cartChangeActionLoadingId)
                      }
                      title={conversation.title || 'New chat'}
                    >
                      <MessageSquare size={17} />

                      <span>
                        {getConversationTitle(conversation)}
                      </span>
                    </button>

                    <button
                      type="button"
                      className="delete-conversation-button"
                      onClick={(event) =>
                        handleDeleteConversation(
                          event,
                          conversation.conversation_id
                        )
                      }
                      disabled={
                        loading ||
                        conversationActionLoading ||
                        Boolean(orderActionLoadingId) ||
                        Boolean(cartChangeActionLoadingId)
                      }
                      aria-label="Delete conversation"
                      title="Delete conversation"
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        <div className="sidebar-bottom">
          <button
            type="button"
            onClick={onEditProfile}
          >
            <Settings2 size={18} />
            Food preferences
          </button>

          <button
            type="button"
            onClick={onLogout}
          >
            <LogOut size={18} />
            Sign out
          </button>
        </div>
      </aside>

      {/* MOBILE SIDEBAR BACKDROP */}

      {sidebarOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-label="Close navigation"
        />
      )}

      {/* MAIN CHAT AREA */}

      <section className="dashboard-main">
        <header className="dashboard-header">
          <button
            type="button"
            className="mobile-menu-button"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation"
          >
            <Menu size={22} />
          </button>

          <div className="dashboard-header-title">
            <Sparkles size={18} />
            <span>Your AI food companion</span>
          </div>

          <div className="dashboard-user">
            <span>{userId}</span>

            <div className="user-avatar">
              {userId.charAt(0).toUpperCase()}
            </div>
          </div>
        </header>

        <div className="chat-content">

          {/* WELCOME SCREEN */}

          {conversationLoading ? (
            <div className="welcome-message">
              <LoaderCircle className="spinner" size={28} />
              <p>Restoring your conversations...</p>
            </div>
          ) : messages.length === 0 ? (
            <div className="welcome-message">
              <div className="genie-icon">
                <Sparkles size={30} />
              </div>

              <p className="chat-eyebrow">
                YOUR PERSONAL FOOD GENIE
              </p>

              <h1>
                Hey, {userId}!
                <br />
                <span>What are you craving today?</span>
              </h1>

              <p className="welcome-subtitle">
                Tell me what you're in the mood for. I'll help you
                discover restaurants and find something delicious.
              </p>

              <div className="suggestion-list">
                <button
                  type="button"
                  onClick={() =>
                    handleSendMessage('Find restaurants near me')
                  }
                >
                  <Utensils size={17} />
                  Find restaurants near me
                </button>

                <button
                  type="button"
                  onClick={() =>
                    handleSendMessage('Suggest vegetarian meals')
                  }
                >
                  <Sparkles size={17} />
                  Suggest vegetarian meals
                </button>

                <button
                  type="button"
                  onClick={() =>
                    handleSendMessage('Show me meals within my budget')
                  }
                >
                  <ShoppingBasket size={17} />
                  Meals within my budget
                </button>
              </div>
            </div>
          ) : (

            /* CHAT MESSAGES */

            <div className="chat-messages" aria-live="polite">
              {messages.map((chatMessage) => (
                <article
                  className={`chat-message ${
                    chatMessage.role === 'user'
                      ? 'user-chat-message'
                      : 'assistant-chat-message'
                  }`}
                  key={chatMessage.id}
                >
                  <div className="chat-message-avatar">
                    {chatMessage.role === 'user' ? (
                      userId.charAt(0).toUpperCase()
                    ) : (
                      <Sparkles size={18} />
                    )}
                  </div>

                  <div className="chat-message-body">
                    <p className="chat-message-sender">
                      {chatMessage.role === 'user'
                        ? 'You'
                        : 'Twiggy'}
                    </p>

                    <div className="chat-message-text markdown-content">
                      {chatMessage.role === 'assistant' ? (
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            table: ({ node, ...props }) => (
                              <div className="markdown-table-wrapper">
                                <table {...props} />
                              </div>
                            ),
                          }}
                        >
                          {chatMessage.content || ''}
                        </ReactMarkdown>
                      ) : (
                        chatMessage.content
                      )}
                    </div>

                    {/* CART CHANGE PREVIEW */}

                    {chatMessage.cartChangePreview &&
                      !chatMessage.cartChangeDismissed && (
                        <CartChangePreviewCard
                          preview={chatMessage.cartChangePreview}
                          message={chatMessage}
                          onConfirm={handleConfirmCartChange}
                          onCancel={handleCancelCartChange}
                          loading={
                            cartChangeActionLoadingId === chatMessage.id
                          }
                        />
                      )}

                    {/* ORDER PREVIEW */}

                    {chatMessage.orderPreview &&
                      !chatMessage.orderPreviewDismissed && (
                        <OrderPreviewCard
                          preview={chatMessage.orderPreview}
                          message={chatMessage}
                          onConfirm={handleConfirmOrder}
                          onDismiss={handleDismissPreview}
                          loading={
                            orderActionLoadingId === chatMessage.id
                          }
                        />
                      )}

                    {/* TOOL ACTIVITY */}

                    {chatMessage.toolCalls?.length > 0 && (
                      <div className="tool-activity">
                        <p className="tool-activity-heading">
                          <Settings2 size={15} />
                          Twiggy's activity
                        </p>

                        {chatMessage.toolCalls.map((toolCall, index) => (
                          <div
                            className="tool-activity-item"
                            key={`${chatMessage.id}-tool-${index}`}
                          >
                            <span className="tool-status-dot" />

                            <span>{toolCall.tool}</span>

                            <span className="tool-status">
                              {toolCall.result?.is_error
                                ? 'Failed'
                                : 'Completed'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </article>
              ))}

              {loading && (
                <div className="chat-loading">
                  <LoaderCircle className="spinner" size={19} />
                  <span>Twiggy is thinking...</span>
                </div>
              )}
            </div>
          )}

          {/* CHAT ERROR */}

          {chatError && (
            <div className="chat-error-message" role="alert">
              {chatError}
            </div>
          )}

          {/* CHAT COMPOSER */}

          <div className="chat-composer">
            <textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder="Ask Twiggy what you'd like to eat..."
              rows={1}
              maxLength={4000}
              disabled={loading || conversationLoading}
            />

            <button
              type="button"
              className="send-message-button"
              onClick={() => handleSendMessage()}
              disabled={
                !message.trim() ||
                loading ||
                conversationLoading
              }
              aria-label="Send message"
              title="Send message"
            >
              {loading ? (
                <LoaderCircle className="spinner" size={19} />
              ) : (
                <Send size={19} />
              )}
            </button>
          </div>

          <p className="composer-disclaimer">
            Twiggy can make mistakes. Please review your order before
            confirming.
          </p>
        </div>
      </section>

      {/* LIVE CART PANEL */}

      <aside className="dashboard-cart">
        <div className="cart-header">
          <div>
            <ShoppingBasket size={20} />
            <h2>Your cart</h2>
          </div>

          <span className="cart-count">
            {cart.item_count}
          </span>
        </div>

        <div className="cart-content">
          {cartLoading ? (
            <div className="cart-loading">
              <LoaderCircle className="spinner" size={22} />
              <p>Loading your cart...</p>
            </div>
          ) : cartError && cart.items.length === 0 ? (
            <div className="cart-error">
              <ShoppingBasket size={28} />
              <h3>Unable to load cart</h3>
              <p>{cartError}</p>

              <button
                type="button"
                onClick={fetchCart}
              >
                Try again
              </button>
            </div>
          ) : cart.items.length === 0 ? (
            <div className="cart-empty">
              <div className="cart-empty-icon">
                <ShoppingBasket size={30} />
              </div>

              <h3>Your cart is empty</h3>

              <p>
                When Twiggy adds meals to your cart, you'll find them here.
              </p>
            </div>
          ) : (
            <div className="cart-items">
              {cart.items.map((item) => (
                <div
                  className="cart-item"
                  key={item.dish_id}
                >
                  <div className="cart-item-top">
                    <div className="cart-item-details">
                      <h3>{item.name}</h3>

                      <span className="cart-dish-id">
                        {item.dish_id}
                      </span>
                    </div>

                    <strong className="cart-item-subtotal">
                      {formatPrice(item.subtotal)}
                    </strong>
                  </div>

                  <div className="cart-item-bottom">
                    <span>Qty: {item.quantity}</span>

                    <span>
                      {formatPrice(item.unit_price)} each
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* CART FOOTER */}

        <div className="cart-footer">
          <div className="cart-total">
            <span>Total</span>
            <strong>{formatPrice(cart.total)}</strong>
          </div>

          <button
            type="button"
            className="checkout-button"
            disabled={
              cart.items.length === 0 ||
              cartLoading ||
              loading ||
              Boolean(cartChangeActionLoadingId)
            }
            onClick={() =>
              handleSendMessage(
                'Proceed to checkout. Use my saved delivery address.'
              )
            }
          >
            Proceed to checkout
          </button>

          {cartError && cart.items.length > 0 && (
            <p className="cart-refresh-warning">
              Cart may be out of date. Refresh to check for updates.

              <button
                type="button"
                onClick={fetchCart}
              >
                Refresh
              </button>
            </p>
          )}
        </div>
      </aside>
    </main>
  )
}

export default Dashboard
