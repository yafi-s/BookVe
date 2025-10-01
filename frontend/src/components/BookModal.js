import React, { useState, useEffect } from 'react';
import ReactDOM from 'react-dom';
import { animated, useSpring } from '@react-spring/web';
import toast from 'react-hot-toast';
import './BookModal.css';

import ProgressBar from './ProgressBar';
import { apiService } from '../services/apiService';

const BookModal = ({ book, onClose, onUpdate, onDelete }) => {
  const [activeTab, setActiveTab] = useState('progress');
  const [tempProgress, setTempProgress] = useState(book.pages_read);
  const [tempStatus, setTempStatus] = useState(book.status);
  const [hasChanges, setHasChanges] = useState(false);
  const [notes, setNotes] = useState([]);
  const [newNote, setNewNote] = useState('');
  const [isAddingNote, setIsAddingNote] = useState(false);
  const [isLoadingNotes, setIsLoadingNotes] = useState(false);

  const progress = book.book_metadata.total_pages > 0
    ? (tempProgress / book.book_metadata.total_pages) * 100
    : 0;

  // Load notes when modal opens
  useEffect(() => {
    const loadNotes = async () => {
      try {
        setIsLoadingNotes(true);
        const notesData = await apiService.getNotes(book.id);
        setNotes(notesData);
      } catch (error) {
        console.error('Failed to load notes:', error);
        // Fallback to notes from book object if API fails
        setNotes(book.notes || []);
      } finally {
        setIsLoadingNotes(false);
      }
    };

    loadNotes();
  }, [book.id, book.notes]);

  // Modal animation - only for opacity and scale, not position
  const modalAnimation = useSpring({
    from: { opacity: 0, transform: 'scale(0.9)' },
    to: { opacity: 1, transform: 'scale(1)' },
    config: { tension: 300, friction: 30 }
  });

  // Prevent body scroll when modal is open
  useEffect(() => {
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = 'unset';
    };
  }, []);

  const handleProgressUpdate = (newProgress) => {
    const newPagesRead = Math.round((newProgress / 100) * book.book_metadata.total_pages);
    setTempProgress(newPagesRead);
    setHasChanges(true);
  };

  const handleStatusChange = (newStatus) => {
    setTempStatus(newStatus);
    setHasChanges(true);
  };

  const handleSave = async () => {
    if (hasChanges) {
      await onUpdate(book.id, { 
        pages_read: tempProgress,
        status: tempStatus 
      });
      toast.success('Changes saved!', { id: 'save-success' });
    }
    onClose();
  };

  const handleCancel = () => {
    onClose();
  };

  const handleBackdropClick = (e) => {
    if (e.target === e.currentTarget) {
      handleCancel();
    }
  };

  const handleAddNote = async () => {
    if (!newNote.trim()) return;

    try {
      setIsAddingNote(true);
      const noteResponse = await apiService.addNote(book.id, newNote);
      setNotes([...notes, noteResponse]);
      setNewNote('');
      toast.success('Note added!');
    } catch (error) {
      toast.error('Failed to add note');
    } finally {
      setIsAddingNote(false);
    }
  };

  const handleDelete = () => {
    if (window.confirm('Are you sure you want to remove this book from your library?')) {
      onDelete(book.id);
      onClose();
    }
  };

  const handleDeleteNote = async (noteId) => {
    if (!window.confirm('Delete this note?')) return;
    try {
      await apiService.deleteNote(book.id, noteId);
      setNotes(notes.filter((n) => n.note_id !== noteId));
      toast.success('Note deleted!');
    } catch (error) {
      toast.error('Failed to delete note');
    }
  };

  const modalContent = (
    <div className="modal-backdrop" onClick={handleBackdropClick}>
      <animated.div className="book-modal" style={modalAnimation} onClick={e => e.stopPropagation()}>
        <button className="modal-delete" onClick={handleDelete} title="Delete book">
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
            <path d="M3 6h14M8 6V4a1 1 0 011-1h2a1 1 0 011 1v2m3 0v9a2 2 0 01-2 2H7a2 2 0 01-2-2V6h10zM10 11v4M8 11v4m4-4v4" 
                  stroke="currentColor" 
                  strokeWidth="1.5" 
                  strokeLinecap="round" 
                  strokeLinejoin="round"/>
          </svg>
        </button>

        <div className="modal-header">
          <div className="modal-book-info">
            {book.book_metadata.cover_image_url && (
              <img
                src={book.book_metadata.cover_image_url}
                alt={book.book_metadata.title}
                className="modal-book-cover"
              />
            )}
            <div className="modal-book-details">
              <h2>{book.book_metadata.title}</h2>
              <p className="modal-author">{book.book_metadata.author}</p>
              {book.source === 'anilist' && (
                <span className="webnovel-badge anilist-badge">Light Novel</span>
              )}
            </div>
          </div>
        </div>

        <div className="modal-tabs">
          <button
            className={`tab ${activeTab === 'progress' ? 'active' : ''}`}
            onClick={() => setActiveTab('progress')}
          >
            Progress
          </button>
          <button
            className={`tab ${activeTab === 'notes' ? 'active' : ''}`}
            onClick={() => setActiveTab('notes')}
          >
            Notes ({notes.length})
          </button>
        </div>

        <div className="modal-content">
          {activeTab === 'progress' && (
            <div className="progress-tab">
              <div className="progress-section">
                <h3>Reading Progress</h3>
                <ProgressBar
                  progress={progress}
                  onProgressChange={handleProgressUpdate}
                />
                <div className="progress-stats">
                  <span>{tempProgress}/{book.book_metadata.total_pages} pages</span>
                  <span className="progress-percentage">{Math.round(progress)}% Complete</span>
                </div>
              </div>

              <div className="status-section">
                <h3>Status</h3>
                <div className="status-buttons">
                  {['To Read', 'Reading', 'Completed'].map(status => (
                    <button
                      key={status}
                      className={`status-btn ${tempStatus === status ? 'active' : ''}`}
                      onClick={() => handleStatusChange(status)}
                    >
                      {status}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {activeTab === 'notes' && (
            <div className="notes-tab">
              {isLoadingNotes ? (
                <div className="loading-notes">Loading notes...</div>
              ) : notes.length === 0 ? (
                <p className="no-notes">No notes yet. Add your first note below!</p>
              ) : (
                <div className="notes-list">
                  {notes.map((note, index) => (
                    <div key={note.note_id || index} className="note-item">
                      <div className="note-text">{note.text}</div>
                      <div className="note-date">
                        {new Date(note.created_at).toLocaleDateString()}
                      </div>
                      <button
                        className="note-delete-btn"
                        title="Delete note"
                        onClick={() => handleDeleteNote(note.note_id)}
                      >
                        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                          <path d="M3 6h14M8 6V4a1 1 0 011-1h2a1 1 0 011 1v2m3 0v9a2 2 0 01-2 2H7a2 2 0 01-2-2V6h10zM10 11v4M8 11v4m4-4v4" 
                                stroke="currentColor" 
                                strokeWidth="1.5" 
                                strokeLinecap="round" 
                                strokeLinejoin="round"/>
                        </svg>
                      </button>
                    </div>
                  ))}
                </div>
              )}
              <textarea
                value={newNote}
                onChange={(e) => setNewNote(e.target.value)}
                placeholder="Add a note..."
                className="note-input"
              />
              <button
                onClick={handleAddNote}
                disabled={!newNote.trim() || isAddingNote}
                className="add-note-btn"
              >
                {isAddingNote ? 'Adding...' : 'Add Note'}
              </button>
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button onClick={handleSave} className="save-btn">
            Save Changes
          </button>
        </div>
      </animated.div>
    </div>
  );

  // Use React Portal to render modal at document body level or #modal-root if present
  return ReactDOM.createPortal(
    modalContent,
    document.getElementById('modal-root') || document.body
  );
};

export default BookModal;